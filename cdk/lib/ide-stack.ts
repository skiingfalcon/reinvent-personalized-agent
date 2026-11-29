import {
  Stack, StackProps, CfnParameter, CfnOutput, Fn, Aws, CfnResource, Duration,
} from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as ssm from 'aws-cdk-lib/aws-ssm';
import * as cloudfront from 'aws-cdk-lib/aws-cloudfront';
import { Construct } from 'constructs';
import { WorkshopConfig, resourceName } from './config';
import {
  CLOUDFRONT_PREFIX_LIST, AMI_SSM_PARAMS, isGraviton,
} from './ide-constants';
import { codeEditorSteps } from './ide-ssm-document';

export interface IdeStackProps extends StackProps {
  readonly workshop: WorkshopConfig;
}

/**
 * IDE / tooling stack: a Graviton EC2 instance running AWS Code Editor Server
 * behind CloudFront + nginx, with the workshop toolchain installed via an SSM
 * bootstrap document, and the source tree landed in the home folder.
 *
 * Ported from `static/cfn/code-editor.yaml`, with one deliberate change: it does
 * NOT run `deploy.sh all`. The application is provisioned by the App stack (so
 * its progress is visible to CloudFormation / Workshop Studio); `deploy.sh`
 * stays on the box only as the participant inner-loop tool
 * (`deploy.sh api|frontend|agentcore`).
 */
export class IdeStack extends Stack {
  constructor(scope: Construct, id: string, props: IdeStackProps) {
    super(scope, id, props);
    const cfg = props.workshop;

    // Workshop Studio passes the built asset zip location; blank ⇒ skip.
    const assetZipS3Path = new CfnParameter(this, 'AssetZipS3Path', {
      type: 'String',
      default: '',
      description: 'S3 path (bucket/key) of the workshop asset zip to unpack into the home folder.',
    });

    // --- AMI selection (Graviton vs x86 by instance family) ---
    const graviton = isGraviton(cfg.instanceType);
    const amiParams = AMI_SSM_PARAMS[cfg.instanceOperatingSystem] ?? AMI_SSM_PARAMS['AmazonLinux-2023'];
    const amiSsmParam = graviton ? amiParams.arm64 : amiParams.amd64;
    const machineImage = ec2.MachineImage.fromSsmParameter(amiSsmParam, {
      os: cfg.instanceOperatingSystem.startsWith('Ubuntu') ? ec2.OperatingSystemType.LINUX : ec2.OperatingSystemType.LINUX,
    });

    // --- Default VPC (the housing app is serverless; the IDE just needs egress) ---
    const vpc = ec2.Vpc.fromLookup(this, 'DefaultVpc', { isDefault: true });

    // --- Security group: ingress ONLY from the CloudFront origin-facing prefix list ---
    const sg = new ec2.SecurityGroup(this, 'SecurityGroup', {
      vpc,
      description: 'Code Editor - only allow CloudFront ingress',
      allowAllOutbound: true,
      securityGroupName: `${resourceName(cfg, 'ide')}-sg`,
    });
    const prefixListId = CLOUDFRONT_PREFIX_LIST[this.region];
    if (prefixListId) {
      sg.addIngressRule(
        ec2.Peer.prefixList(prefixListId),
        ec2.Port.tcp(80),
        'HTTP from com.amazonaws.global.cloudfront.origin-facing',
      );
    }
    // If the region is not in the map, synth still succeeds; ingress must then be
    // added out-of-band. Surfaced as an output so it is not silent.

    // --- Instance role: AdministratorAccess (*:*) by design ---
    // The workshop runs in a burner account destroyed right after the event, and
    // this box runs `cdk bootstrap` + `cdk deploy` (creates the cdk-* roles,
    // assumes them, writes SSM/KMS…). Scoping the role buys nothing here and has
    // already broken deploys once. The PARTICIPANT console role is the scoped
    // one: static/iam-policy.json.
    const role = new iam.Role(this, 'InstanceRole', {
      assumedBy: new iam.CompositePrincipal(
        new iam.ServicePrincipal('ec2.amazonaws.com'),
        new iam.ServicePrincipal('ssm.amazonaws.com'),
      ),
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('AdministratorAccess'),
      ],
    });

    // --- EC2 instance ---
    const instance = new ec2.Instance(this, 'CodeEditorInstance', {
      vpc,
      vpcSubnets: { subnetType: ec2.SubnetType.PUBLIC },
      instanceType: new ec2.InstanceType(cfg.instanceType),
      machineImage,
      securityGroup: sg,
      role,
      blockDevices: [{
        deviceName: cfg.instanceOperatingSystem === 'AmazonLinux-2023' ? '/dev/xvda' : '/dev/sda1',
        volume: ec2.BlockDeviceVolume.ebs(cfg.instanceVolumeSize, {
          volumeType: ec2.EbsDeviceVolumeType.GP3,
          encrypted: true,
          deleteOnTermination: true,
        }),
      }],
      detailedMonitoring: true,
    });
    instance.instance.addPropertyOverride('UserData', Fn.base64([
      '#cloud-config',
      `hostname: ${resourceName(cfg, 'ide')}`,
      'runcmd:',
      `  - mkdir -p ${cfg.homeFolder} && chown -R ${cfg.codeEditorUser}:${cfg.codeEditorUser} ${cfg.homeFolder}`,
    ].join('\n')));

    // Static EIP so the instance keeps a stable address across restarts.
    const eip = new ec2.CfnEIP(this, 'InstanceEIP', { domain: 'vpc' });
    const eipAssociation = new ec2.CfnEIPAssociation(this, 'EIPAssociation', {
      allocationId: eip.attrAllocationId,
      instanceId: instance.instanceId,
    });

    // --- SSM bootstrap document (toolchain + Code Editor; no detached deploy) ---
    const doc = new ssm.CfnDocument(this, 'CodeEditorSSMDoc', {
      documentType: 'Command',
      documentFormat: 'JSON',
      content: {
        schemaVersion: '2.2',
        description: 'Bootstrap Code Editor instance (workshop toolchain, no app deploy)',
        parameters: {
          CodeEditorPassword: { type: 'String', default: Aws.STACK_ID },
          Region: { type: 'String', default: this.region },
          AssetZipS3Path: { type: 'String', default: assetZipS3Path.valueAsString },
        },
        mainSteps: codeEditorSteps(cfg, cfg.homeFolder),
      },
    });

    // Run the document on the instance via an SSM association targeting its id.
    new ssm.CfnAssociation(this, 'RunCodeEditorSSMDoc', {
      name: doc.ref,
      targets: [{ key: 'InstanceIds', values: [instance.instanceId] }],
      parameters: {
        AssetZipS3Path: [assetZipS3Path.valueAsString],
      },
    });

    // --- CloudFront in front of the instance (HTTP origin → nginx :80) ---
    const cachePolicy = new cloudfront.CfnCachePolicy(this, 'CachePolicy', {
      cachePolicyConfig: {
        name: `${resourceName(cfg, 'ide')}-${Fn.select(0, Fn.split('-', Fn.select(2, Fn.split('/', Aws.STACK_ID))))}`,
        defaultTtl: Duration.days(1).toSeconds(),
        maxTtl: Duration.days(365).toSeconds(),
        minTtl: 1,
        parametersInCacheKeyAndForwardedToOrigin: {
          cookiesConfig: { cookieBehavior: 'all' },
          headersConfig: {
            headerBehavior: 'whitelist',
            headers: [
              'Accept-Charset', 'Authorization', 'Origin', 'Accept',
              'Referer', 'Host', 'Accept-Language', 'Accept-Datetime',
            ],
          },
          queryStringsConfig: { queryStringBehavior: 'all' },
          enableAcceptEncodingGzip: true,
          enableAcceptEncodingBrotli: true,
        },
      },
    });

    const distribution = new cloudfront.CfnDistribution(this, 'CloudFrontDistribution', {
      distributionConfig: {
        enabled: true,
        httpVersion: 'http2and3',
        origins: [{
          id: 'CodeEditorOrigin',
          // CloudFront REJECTS a raw IP as an origin domain — use the instance's
          // public DNS name (matches the legacy code-editor.yaml, which used
          // !GetAtt CodeEditorInstance.PublicDnsName). The EIP association below
          // makes this DNS name stable.
          domainName: instance.instancePublicDnsName,
          customOriginConfig: {
            originProtocolPolicy: 'http-only',
            httpPort: 80,
            httpsPort: 443,
            originSslProtocols: ['TLSv1.2'],
          },
        }],
        defaultCacheBehavior: {
          targetOriginId: 'CodeEditorOrigin',
          viewerProtocolPolicy: 'redirect-to-https',
          cachePolicyId: cachePolicy.ref,
          // Managed-AllViewer origin request policy — forwards all headers/cookies/
          // query strings, which the Code Editor websocket handshake needs.
          originRequestPolicyId: '216adef6-5c7f-47e4-b989-5492eafa07d3',
          allowedMethods: ['GET', 'HEAD', 'OPTIONS', 'PUT', 'POST', 'PATCH', 'DELETE'],
        },
      },
    });
    // The public DNS name only reflects the EIP once the association exists.
    distribution.addDependency(eipAssociation);

    // --- Outputs ---
    new CfnOutput(this, 'IdeUrl', {
      value: Fn.sub('https://${Domain}', {
        Domain: (distribution as CfnResource).getAtt('DomainName').toString(),
      }),
      description: 'URL of the Code Editor (password = the stack id)',
    });
    new CfnOutput(this, 'InstanceId', { value: instance.instanceId });
    new CfnOutput(this, 'InstancePublicIp', { value: eip.ref });
    if (!prefixListId) {
      new CfnOutput(this, 'PrefixListWarning', {
        value: `No CloudFront prefix list mapped for region ${this.region}; add SG ingress out-of-band.`,
      });
    }
  }
}

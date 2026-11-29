import { RemovalPolicy, DockerImage } from 'aws-cdk-lib';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as cloudfront from 'aws-cdk-lib/aws-cloudfront';
import * as origins from 'aws-cdk-lib/aws-cloudfront-origins';
import * as s3deploy from 'aws-cdk-lib/aws-s3-deployment';
import { Source } from 'aws-cdk-lib/aws-s3-deployment';
import { Construct } from 'constructs';
import { WorkshopConfig, resourceName, PATHS } from './config';

export interface FrontendProps {
  readonly cfg: WorkshopConfig;
}

/** Runtime endpoints written to /config.js at deploy time. */
export interface FrontendDeployInputs {
  readonly apiUrl: string;
  readonly wsUrl: string;
  readonly userPoolId: string;
  readonly userPoolClientId: string;
  readonly region: string;
}

/**
 * S3 + CloudFront frontend, ported from the frontend resources in
 * `04-services.yaml` and the build/sync/invalidate that `deploy.sh
 * deploy_frontend` did imperatively.
 *
 * - Private bucket, CloudFront OAC only (no public access).
 * - SPA error routing: 403/404 → /index.html (200).
 * - `deploy()` builds the SPA (endpoint-agnostic), syncs it to S3, THEN writes a
 *   separate `/config.js` from the real stack outputs, and invalidates
 *   CloudFront — all in-stack, so it is part of the visible completion.
 *
 * WHY RUNTIME CONFIG (not build-time VITE_* baking): CDK asset bundling runs at
 * synth/deploy time on the build host, where the API URL and Cognito ids are
 * still unresolved CloudFormation tokens — baking them produced an SPA with
 * EMPTY endpoints (blank screen: Cognito init throws on boot). Instead the SPA
 * reads `window.__APP_CONFIG__` from `/config.js`, which a second
 * `BucketDeployment` writes from the real values via `Source.data` (which DOES
 * resolve tokens at deploy time). See code/frontend/src/utils/config.js.
 *
 * The bucket + distribution are created in the constructor (so the CloudFront
 * domain is available for the API's CORS config); `deploy()` runs once the
 * API/WS/Cognito endpoints exist — breaking the CORS↔endpoint cycle.
 */
export class Frontend extends Construct {
  readonly bucket: s3.Bucket;
  readonly distribution: cloudfront.Distribution;
  private readonly cfg: WorkshopConfig;

  /** The public HTTPS URL of the deployed UI. */
  get url(): string {
    return `https://${this.distribution.distributionDomainName}`;
  }

  /** The CloudFront domain (no scheme) — for API CORS allow-origins. */
  get domain(): string {
    return this.distribution.distributionDomainName;
  }

  constructor(scope: Construct, id: string, props: FrontendProps) {
    super(scope, id);
    const { cfg } = props;
    this.cfg = cfg;

    this.bucket = new s3.Bucket(this, 'FrontendBucket', {
      bucketName: resourceName(cfg, `frontend-${process.env.CDK_DEFAULT_ACCOUNT ?? ''}`).replace(/-$/, ''),
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      removalPolicy: RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });

    this.distribution = new cloudfront.Distribution(this, 'Distribution', {
      defaultRootObject: 'index.html',
      defaultBehavior: {
        origin: origins.S3BucketOrigin.withOriginAccessControl(this.bucket),
        viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
        cachePolicy: cloudfront.CachePolicy.CACHING_OPTIMIZED,
        compress: true,
      },
      errorResponses: [
        { httpStatus: 403, responseHttpStatus: 200, responsePagePath: '/index.html' },
        { httpStatus: 404, responseHttpStatus: 200, responsePagePath: '/index.html' },
      ],
    });
  }

  /**
   * Build the SPA (endpoint-agnostic) → S3, then write /config.js from the real
   * stack outputs, then invalidate CloudFront. Call once APIs + Cognito exist.
   */
  deploy(inputs: FrontendDeployInputs): void {
    // 1) Build + sync the app bundle. NO VITE_* endpoint env — endpoints are
    //    injected at runtime via /config.js (below). Docker-only bundling
    //    (deterministic; no local.tryBundle stale-asset footgun).
    new s3deploy.BucketDeployment(this, 'DeployFrontend', {
      destinationBucket: this.bucket,
      distribution: this.distribution,
      distributionPaths: ['/*'],
      prune: true,
      // The SPA build ships a placeholder public/config.js. Without this, a deploy that changes only
      // the frontend uploads it over the real one, and DeployConfig - whose inputs did not change -
      // never runs to put it back: the site loads with no API URL and renders nothing (2026-09-27).
      // Excluded files are neither uploaded nor pruned, so DeployConfig's copy is the only one.
      exclude: ['config.js'],
      sources: [
        Source.asset(PATHS.frontend, {
          bundling: {
            image: DockerImage.fromRegistry('node:20-slim'),
            command: [
              'bash', '-c',
              [
                // The bundling container runs as a non-root uid whose HOME isn't
                // writable → npm's default /.npm cache throws EACCES. Point HOME
                // + npm cache at writable /tmp.
                'export HOME=/tmp npm_config_cache=/tmp/.npm',
                'npm ci --no-audit --no-fund || npm install --no-audit --no-fund',
                // vite.config.js's default outDir is ../.build/frontend, which
                // resolves OUTSIDE the mounted /asset-input (to /.build, not
                // writable). Override outDir to the writable /asset-output so the
                // built SPA lands directly where CDK collects the asset.
                'npm run build -- --outDir /asset-output --emptyOutDir',
              ].join(' && '),
            ],
          },
        }),
      ],
    });

    // 2) Write /config.js from the REAL endpoints. Source.data resolves CFN
    //    tokens at deploy time (unlike build-time env baking). prune:false so it
    //    does not delete the app bundle deployed above. The classic <script
    //    src="/config.js"> in index.html sets window.__APP_CONFIG__ before the
    //    module bundle runs.
    const configJs = [
      'window.__APP_CONFIG__ = {',
      `  apiUrl: ${JSON.stringify(inputs.apiUrl)},`,
      `  wsUrl: ${JSON.stringify(inputs.wsUrl)},`,
      `  region: ${JSON.stringify(inputs.region)},`,
      `  userPoolId: ${JSON.stringify(inputs.userPoolId)},`,
      `  userPoolClientId: ${JSON.stringify(inputs.userPoolClientId)}`,
      '};',
      '',
    ].join('\n');

    new s3deploy.BucketDeployment(this, 'DeployConfig', {
      destinationBucket: this.bucket,
      distribution: this.distribution,
      distributionPaths: ['/config.js'],
      prune: false, // keep the app bundle from DeployFrontend
      sources: [Source.data('config.js', configJs)],
      // Ensure config lands after the app bundle so a fresh bucket has both.
    }).node.addDependency(this.node.findChild('DeployFrontend'));

    void this.cfg;
  }
}

import { Duration, CustomResource, Stack } from 'aws-cdk-lib';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as cognito from 'aws-cdk-lib/aws-cognito';
import { Provider } from 'aws-cdk-lib/custom-resources';
import { Construct } from 'constructs';
import * as path from 'path';
import { WorkshopConfig, resourceName, PATHS } from './config';
import { DataTables } from './data-tables';

export interface SetupProps {
  readonly cfg: WorkshopConfig;
  readonly userPool: cognito.IUserPool;
  readonly tables: DataTables;
}

/**
 * Replaces `deploy.sh setup`: creates the Cognito demo user
 * (demo@example.com / Demo1234!) and seeds all persona data into DynamoDB.
 *
 * Implemented as a CloudFormation Custom Resource so it runs as part of stack
 * creation and BLOCKS completion until seeding succeeds — this is the piece
 * that made the legacy detached `deploy.sh setup` invisible. The handler
 * packages the same `data/scripts/seed.py` the CLI used and invokes it in-process.
 *
 * Idempotent: Cognito user creation tolerates "already exists"; the seed
 * scripts overwrite rows (PutItem), so re-running on stack update is safe.
 */
export class Setup extends Construct {
  constructor(scope: Construct, id: string, props: SetupProps) {
    super(scope, id);
    const { cfg, userPool, tables } = props;
    const stack = Stack.of(this);

    // The handler needs the seed scripts + data. We package the whole data dir
    // (personas, listings, suburbs, regions) alongside a thin on_event handler.
    const onEvent = new lambda.Function(this, 'SetupFn', {
      functionName: resourceName(cfg, 'setup'),
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'setup_handler.on_event',
      architecture: lambda.Architecture.ARM_64,
      timeout: Duration.minutes(10),
      memorySize: 1024,
      // Bundle the data dir + this construct's setup_handler.py. seed.py shells
      // out to sibling seed_*.py scripts, so the entire data/ tree must be
      // present. The handler lives in the CDK's own lambda/setup dir and is
      // bind-mounted in at /handler, then copied to the package root.
      code: lambda.Code.fromAsset(PATHS.data, {
        bundling: {
          image: lambda.Runtime.PYTHON_3_12.bundlingImage,
          volumes: [{ hostPath: PATHS.setupHandler, containerPath: '/handler' }],
          command: [
            'bash', '-c',
            [
              'cp -au . /asset-output',
              'cp /handler/setup_handler.py /asset-output/setup_handler.py',
              // Drop caches.
              'find /asset-output -name __pycache__ -type d -prune -exec rm -rf {} + || true',
            ].join(' && '),
          ],
        },
      }),
      environment: {
        USER_POOL_ID: userPool.userPoolId,
        DEMO_EMAIL: 'demo@example.com',
        DEMO_PASSWORD: 'Demo1234!',
        // Seed scripts resolve table names by ${project}-* convention.
        PROJECT_NAME: cfg.projectName,
        SEED_ENTRYPOINT: 'scripts/seed.py',
      },
    });

    // Handler needs: Cognito admin user ops + DynamoDB writes on project tables.
    onEvent.addToRolePolicy(new iam.PolicyStatement({
      actions: [
        'cognito-idp:AdminCreateUser',
        'cognito-idp:AdminSetUserPassword',
      ],
      resources: [userPool.userPoolArn],
    }));
    tables.all.forEach((t) => t.grantReadWriteData(onEvent));

    const provider = new Provider(this, 'SetupProvider', {
      onEventHandler: onEvent,
    });

    // Trigger on create/update. The DependsOn edges to tables + pool are added
    // by AppStack (the resource must run after both exist).
    new CustomResource(this, 'SetupResource', {
      serviceToken: provider.serviceToken,
      properties: {
        // Change this to force a re-seed on redeploy if needed.
        SeedVersion: '2',
      },
    });

    void stack;
    void path;
  }
}

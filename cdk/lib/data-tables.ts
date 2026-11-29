import { RemovalPolicy } from 'aws-cdk-lib';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import { Construct } from 'constructs';
import { WorkshopConfig, resourceName } from './config';

/**
 * The six DynamoDB tables, ported 1:1 from `code/infra/03-dynamodb.yaml`.
 *
 * All PAY_PER_REQUEST with point-in-time recovery. `sessions` additionally has
 * a TTL attribute (`ttl`). Table names are `${project}-<name>` because the
 * Lambdas resolve them by literal name via environment variables.
 *
 * RemovalPolicy.DESTROY: workshop accounts are ephemeral and torn down at the
 * end of the event, so tables should not survive a stack delete.
 */
export class DataTables extends Construct {
  readonly sessions: dynamodb.Table;
  readonly profiles: dynamodb.Table;
  readonly transactions: dynamodb.Table;
  readonly listings: dynamodb.Table;
  readonly suburbs: dynamodb.Table;
  readonly config: dynamodb.Table;

  /** All tables, for convenience when granting blanket access. */
  readonly all: dynamodb.Table[];

  constructor(scope: Construct, id: string, cfg: WorkshopConfig) {
    super(scope, id);

    const common = {
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: true },
      removalPolicy: RemovalPolicy.DESTROY,
    };

    this.sessions = new dynamodb.Table(this, 'Sessions', {
      tableName: resourceName(cfg, 'sessions'),
      partitionKey: { name: 'session_id', type: dynamodb.AttributeType.STRING },
      timeToLiveAttribute: 'ttl',
      ...common,
    });

    this.profiles = new dynamodb.Table(this, 'Profiles', {
      tableName: resourceName(cfg, 'profiles'),
      partitionKey: { name: 'profile_id', type: dynamodb.AttributeType.STRING },
      ...common,
    });

    this.transactions = new dynamodb.Table(this, 'Transactions', {
      tableName: resourceName(cfg, 'transactions'),
      partitionKey: { name: 'profile_id', type: dynamodb.AttributeType.STRING },
      ...common,
    });

    this.listings = new dynamodb.Table(this, 'Listings', {
      tableName: resourceName(cfg, 'listings'),
      partitionKey: { name: 'listing_id', type: dynamodb.AttributeType.STRING },
      ...common,
    });

    this.suburbs = new dynamodb.Table(this, 'Suburbs', {
      tableName: resourceName(cfg, 'suburbs'),
      partitionKey: { name: 'region_id', type: dynamodb.AttributeType.STRING },
      ...common,
    });

    this.config = new dynamodb.Table(this, 'Config', {
      tableName: resourceName(cfg, 'config'),
      partitionKey: { name: 'config_id', type: dynamodb.AttributeType.STRING },
      ...common,
    });

    this.all = [
      this.sessions, this.profiles, this.transactions,
      this.listings, this.suburbs, this.config,
    ];
  }
}

import { RemovalPolicy } from 'aws-cdk-lib';
import * as cognito from 'aws-cdk-lib/aws-cognito';
import { Construct } from 'constructs';
import { WorkshopConfig, resourceName } from './config';

/**
 * Cognito user pool + web client, ported from the AUTH section of
 * `code/infra/02-api.yaml`.
 *
 * - Sign-in with email (email is the username), auto-verified.
 * - Password policy: 8+ chars, upper/lower/number/symbol.
 * - `name` + `email` required, mutable.
 * - Client has no secret (public SPA), SRP + USER_PASSWORD + REFRESH auth flows,
 *   and PreventUserExistenceErrors enabled.
 *
 * The HTTP API's JWT authorizer (Stage 3) uses this pool as issuer and the
 * client id as audience.
 */
export class Auth extends Construct {
  readonly userPool: cognito.UserPool;
  readonly userPoolClient: cognito.UserPoolClient;

  constructor(scope: Construct, id: string, cfg: WorkshopConfig) {
    super(scope, id);

    this.userPool = new cognito.UserPool(this, 'UserPool', {
      userPoolName: resourceName(cfg, 'users'),
      signInAliases: { email: true },
      autoVerify: { email: true },
      selfSignUpEnabled: false,
      standardAttributes: {
        email: { required: true, mutable: true },
        fullname: { required: true, mutable: true },
      },
      passwordPolicy: {
        minLength: 8,
        requireLowercase: true,
        requireUppercase: true,
        requireDigits: true,
        requireSymbols: true,
      },
      removalPolicy: RemovalPolicy.DESTROY,
    });

    this.userPoolClient = this.userPool.addClient('WebClient', {
      userPoolClientName: resourceName(cfg, 'web'),
      generateSecret: false,
      preventUserExistenceErrors: true,
      authFlows: {
        userSrp: true,
        userPassword: true,
        // REFRESH_TOKEN_AUTH is always enabled by Cognito.
      },
    });
  }
}

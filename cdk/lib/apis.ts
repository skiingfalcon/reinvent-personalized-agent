import { Stack, Duration } from 'aws-cdk-lib';
import * as apigwv2 from 'aws-cdk-lib/aws-apigatewayv2';
import * as apigwv2Integrations from 'aws-cdk-lib/aws-apigatewayv2-integrations';
import * as apigwv2Authorizers from 'aws-cdk-lib/aws-apigatewayv2-authorizers';
import * as cognito from 'aws-cdk-lib/aws-cognito';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import { Construct } from 'constructs';
import { WorkshopConfig, resourceName } from './config';

export interface ApisProps {
  readonly cfg: WorkshopConfig;
  readonly apiFunction: lambda.IFunction;
  readonly userPool: cognito.IUserPool;
  readonly userPoolClient: cognito.IUserPoolClient;
  /** CORS allow-origins (localhost + CloudFront domain once known). */
  readonly allowOrigins: string[];
}

/**
 * HTTP API + WebSocket API, ported from the API Gateway resources in
 * `02-api.yaml` (HTTP, Cognito JWT) and `04-services.yaml` (WebSocket).
 *
 * HTTP routes match `backend/api/index.py` exactly: `/health` is public; every
 * other route requires the Cognito JWT authorizer. WebSocket has the four
 * routes ($connect, $disconnect, $default, sendMessage) on the `production`
 * stage, all integrated to the same API Lambda.
 */
export class Apis extends Construct {
  readonly httpApi: apigwv2.HttpApi;
  readonly webSocketApi: apigwv2.WebSocketApi;
  readonly webSocketStage: apigwv2.WebSocketStage;

  get httpApiUrl(): string {
    return this.httpApi.apiEndpoint;
  }

  get webSocketUrl(): string {
    return this.webSocketStage.url;
  }

  constructor(scope: Construct, id: string, props: ApisProps) {
    super(scope, id);
    const { cfg, apiFunction, userPool, userPoolClient, allowOrigins } = props;
    const stack = Stack.of(this);

    const integration = new apigwv2Integrations.HttpLambdaIntegration(
      'ApiIntegration', apiFunction,
    );

    // ===== HTTP API (02-api.yaml) =====
    this.httpApi = new apigwv2.HttpApi(this, 'HttpApi', {
      apiName: resourceName(cfg, 'api'),
      corsPreflight: {
        allowOrigins,
        allowMethods: [
          apigwv2.CorsHttpMethod.GET,
          apigwv2.CorsHttpMethod.POST,
          apigwv2.CorsHttpMethod.OPTIONS,
        ],
        allowHeaders: ['Content-Type', 'Authorization', 'X-Profile-Id'],
        allowCredentials: true,
        exposeHeaders: ['Set-Cookie'],
      },
    });

    const authorizer = new apigwv2Authorizers.HttpUserPoolAuthorizer(
      'CognitoJWT', userPool, {
        userPoolClients: [userPoolClient],
      },
    );

    // Public route.
    this.httpApi.addRoutes({
      path: '/health',
      methods: [apigwv2.HttpMethod.GET],
      integration,
    });

    // Authenticated routes — match index.py router exactly.
    const authed: Array<[string, apigwv2.HttpMethod]> = [
      ['/state', apigwv2.HttpMethod.GET],
      ['/profiles', apigwv2.HttpMethod.GET],
      ['/metrics', apigwv2.HttpMethod.GET],
      ['/settings', apigwv2.HttpMethod.GET],
      ['/chat', apigwv2.HttpMethod.POST],
      ['/simulate', apigwv2.HttpMethod.POST],
      ['/consent', apigwv2.HttpMethod.POST],
      ['/profile', apigwv2.HttpMethod.POST],
      ['/search', apigwv2.HttpMethod.POST],
      ['/dismiss', apigwv2.HttpMethod.POST],
      ['/settings', apigwv2.HttpMethod.POST],
      ['/warmup', apigwv2.HttpMethod.POST],
    ];
    authed.forEach(([path, method]) => {
      this.httpApi.addRoutes({ path, methods: [method], integration, authorizer });
    });

    // ===== WebSocket API (04-services.yaml) =====
    // IMPORTANT: each route needs its OWN WebSocketLambdaIntegration instance.
    // A single shared integration object only adds the lambda:InvokeFunction
    // resource-policy permission for the FIRST route it is bound to ($connect),
    // so the other routes (notably sendMessage) get an AccessDenied on invoke —
    // API Gateway then silently drops the frame and the client hangs forever on
    // "Thinking..." with no error pushed back. Distinct instances → one scoped
    // permission per route.
    const wsIntegrationFor = (id: string) =>
      new apigwv2Integrations.WebSocketLambdaIntegration(id, apiFunction);

    this.webSocketApi = new apigwv2.WebSocketApi(this, 'WebSocketApi', {
      apiName: resourceName(cfg, 'ws'),
      connectRouteOptions: { integration: wsIntegrationFor('WsConnectIntegration') },
      disconnectRouteOptions: { integration: wsIntegrationFor('WsDisconnectIntegration') },
      defaultRouteOptions: { integration: wsIntegrationFor('WsDefaultIntegration') },
    });
    this.webSocketApi.addRoute('sendMessage', {
      integration: wsIntegrationFor('WsSendMessageIntegration'),
    });

    this.webSocketStage = new apigwv2.WebSocketStage(this, 'WebSocketStage', {
      webSocketApi: this.webSocketApi,
      stageName: 'production',
      autoDeploy: true,
    });

    void stack;
    void Duration;
  }
}

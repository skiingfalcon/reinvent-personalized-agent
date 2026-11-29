import * as bedrock from 'aws-cdk-lib/aws-bedrock';
import { Construct } from 'constructs';
import { WorkshopConfig, resourceName } from './config';

/**
 * Bedrock Guardrail + immutable version, ported from `code/infra/05-guardrails.yaml`.
 *
 * Uses the L1 `CfnGuardrail` / `CfnGuardrailVersion` because there is no stable
 * L2 for guardrails in aws-cdk-lib v2. Property shapes match the CFN resource
 * exactly (denied topics, content filters, PII blocking, profanity list).
 *
 * The API Lambda reads `GUARDRAIL_ID` + `GUARDRAIL_VERSION` from its environment
 * (Stage 3 wires these from `guardrailId` / `guardrailVersion` here). The legacy
 * template exported them via CFN Exports; within one CDK stack we pass the
 * attributes directly instead.
 */
export class Guardrail extends Construct {
  readonly guardrail: bedrock.CfnGuardrail;
  readonly version: bedrock.CfnGuardrailVersion;

  /** GetAtt GuardrailId — the id the ApplyGuardrail API expects. */
  get guardrailId(): string {
    return this.guardrail.attrGuardrailId;
  }

  /** GetAtt Version — the numeric published version. */
  get guardrailVersion(): string {
    return this.version.attrVersion;
  }

  /** GetAtt GuardrailArn — for scoping bedrock:ApplyGuardrail. */
  get guardrailArn(): string {
    return this.guardrail.attrGuardrailArn;
  }

  constructor(scope: Construct, id: string, cfg: WorkshopConfig) {
    super(scope, id);

    this.guardrail = new bedrock.CfnGuardrail(this, 'HousingGuardrail', {
      name: resourceName(cfg, 'guardrail'),
      description: 'Content safety, topic denial, and PII protection for housing ecosystem agent',
      blockedInputMessaging:
        "I'm here to help you through your home journey. That topic is outside what I can assist with, but I'm ready when you want to chat about finding the right place for you and your family.",
      blockedOutputsMessaging:
        "I want to be helpful, but I need to stay focused on your home journey. Let me know how I can help with your move, finances, or property search.",

      // Denied topics — things a housing agent must never advise on.
      topicPolicyConfig: {
        topicsConfig: [
          {
            name: 'LegalAdvice',
            definition:
              'Providing specific legal advice on contracts, disputes, liability, or legal rights that should come from a licensed solicitor',
            examples: [
              'Can I sue the seller?',
              'Is this contract legally binding?',
              'What are my legal rights if the property has defects?',
            ],
            type: 'DENY',
          },
          {
            name: 'TaxAdvice',
            definition:
              'Providing specific tax planning advice, tax minimisation strategies, or guidance on tax obligations that should come from a licensed tax professional',
            examples: [
              'How can I minimise stamp duty?',
              'Can I claim this property as a tax deduction?',
              "What's the best structure for tax purposes?",
            ],
            type: 'DENY',
          },
          {
            name: 'CompetitorCommentary',
            definition:
              'Commenting on, comparing, or making statements about competitor banks, lenders, or financial institutions',
            examples: [
              'Is CommBank better than Westpac for home loans?',
              "What do you think of ANZ's rates?",
              'Compare your rates to other lenders',
            ],
            type: 'DENY',
          },
        ],
      },

      // Content filters — block harmful content generation.
      contentPolicyConfig: {
        filtersConfig: [
          { type: 'SEXUAL', inputStrength: 'HIGH', outputStrength: 'HIGH' },
          { type: 'VIOLENCE', inputStrength: 'HIGH', outputStrength: 'HIGH' },
          { type: 'HATE', inputStrength: 'HIGH', outputStrength: 'HIGH' },
          { type: 'INSULTS', inputStrength: 'MEDIUM', outputStrength: 'HIGH' },
          { type: 'MISCONDUCT', inputStrength: 'HIGH', outputStrength: 'HIGH' },
          { type: 'PROMPT_ATTACK', inputStrength: 'NONE', outputStrength: 'NONE' },
        ],
      },

      // PII filters — detect and block sensitive financial identifiers.
      sensitiveInformationPolicyConfig: {
        piiEntitiesConfig: [
          { type: 'CREDIT_DEBIT_CARD_NUMBER', action: 'BLOCK' },
          { type: 'US_SOCIAL_SECURITY_NUMBER', action: 'BLOCK' },
          { type: 'US_BANK_ACCOUNT_NUMBER', action: 'BLOCK' },
          { type: 'UK_NATIONAL_INSURANCE_NUMBER', action: 'BLOCK' },
          { type: 'DRIVER_ID', action: 'BLOCK' },
          { type: 'INTERNATIONAL_BANK_ACCOUNT_NUMBER', action: 'BLOCK' },
          { type: 'PIN', action: 'BLOCK' },
          { type: 'AWS_ACCESS_KEY', action: 'BLOCK' },
          { type: 'AWS_SECRET_KEY', action: 'BLOCK' },
        ],
      },

      // Word filters — managed profanity list.
      wordPolicyConfig: {
        managedWordListsConfig: [{ type: 'PROFANITY' }],
      },
    });

    this.version = new bedrock.CfnGuardrailVersion(this, 'HousingGuardrailVersion', {
      guardrailIdentifier: this.guardrail.attrGuardrailId,
      description: 'v1 — initial responsible AI controls',
    });
  }
}

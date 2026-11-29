/**
 * IDE stack constants ported from `static/cfn/code-editor.yaml`.
 *
 * The CloudFront origin-facing managed prefix list is region-specific and has
 * no CloudFormation pseudo-parameter, so the template hard-codes a per-region
 * map. We reproduce it here. (Values from
 * `aws ec2 describe-managed-prefix-lists` for
 * `com.amazonaws.global.cloudfront.origin-facing`.)
 */
export const CLOUDFRONT_PREFIX_LIST: Record<string, string> = {
  'ap-northeast-1': 'pl-58a04531',
  'ap-northeast-2': 'pl-22a6434b',
  'ap-northeast-3': 'pl-31a14458',
  'ap-south-1': 'pl-9aa247f3',
  'ap-southeast-1': 'pl-31a34658',
  'ap-southeast-2': 'pl-b8a742d1',
  'ca-central-1': 'pl-38a64351',
  'eu-central-1': 'pl-a3a144ca',
  'eu-north-1': 'pl-fab65393',
  'eu-west-1': 'pl-4fa04526',
  'eu-west-2': 'pl-93a247fa',
  'eu-west-3': 'pl-75b1541c',
  'sa-east-1': 'pl-5da64334',
  'us-east-1': 'pl-3b927c52',
  'us-east-2': 'pl-b6a144df',
  'us-west-1': 'pl-4ea04527',
  'us-west-2': 'pl-82a045eb',
};

/**
 * AMI SSM public-parameter paths per OS + architecture, from the Mappings block
 * of `code-editor.yaml`. Graviton (arm64) vs x86_64 is chosen by instance type.
 */
export const AMI_SSM_PARAMS: Record<string, { arm64: string; amd64: string }> = {
  'AmazonLinux-2023': {
    arm64: '/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64',
    amd64: '/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64',
  },
  'Ubuntu-22': {
    arm64: '/aws/service/canonical/ubuntu/server/jammy/stable/current/arm64/hvm/ebs-gp2/ami-id',
    amd64: '/aws/service/canonical/ubuntu/server/jammy/stable/current/amd64/hvm/ebs-gp2/ami-id',
  },
  'Ubuntu-24': {
    arm64: '/aws/service/canonical/ubuntu/server/noble/stable/current/arm64/hvm/ebs-gp3/ami-id',
    amd64: '/aws/service/canonical/ubuntu/server/noble/stable/current/amd64/hvm/ebs-gp3/ami-id',
  },
};

/** Graviton iff the instance family contains 'g' but does not start with 'g'. */
export function isGraviton(instanceType: string): boolean {
  const family = instanceType.split('.')[0]; // e.g. m8g, c7gd, m5, g5
  const containsG = family.includes('g');
  const startsWithG = family.startsWith('g');
  return containsG && !startsWithG;
}

# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!-- towncrier release notes start -->

## 3.6.29 (2026-12-31)


### Improvements

- Bumped ocean version to ^1.2.2


## 3.6.28 (2026-12-30)


### Improvements

- Bumped ocean version to ^1.2.0


## 3.6.27 (2026-12-29)


### Improvements

- Bumped ocean version to ^1.1.1


## 3.6.26 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.1.0


## 3.6.25 (2026-12-28)


### Improvements

- Bumped ocean version to ^1.0.1


## 3.6.24 (2026-12-27)


### Improvements

- Bumped ocean version to ^1.0.0


## 3.6.23 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.74.0


## 3.6.22 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.73.0


## 3.6.21 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.72.0


## 3.6.20 (2026-12-24)


### Improvements

- Bumped ocean version to ^0.71.0


## 3.6.19 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.70.0


## 3.6.18 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.69.0


## 3.6.17 (2026-12-23)


### Improvements

- Bumped ocean version to ^0.68.0


## 3.6.16 (2026-12-22)


### Bug Fixes

- Reduced memory usage on multi-account setups by sharing the botocore service-model cache across per-account sessions instead of caching it once per account. Credentials remain per account.


## 3.6.15 (2026-12-21)


### Improvements

- Bumped ocean version to ^0.67.5


## 3.6.14 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.4


## 3.6.13 (2026-12-17)


### Improvements

- Bumped ocean version to ^0.67.3


## 3.6.12 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.2


## 3.6.11 (2026-12-15)


### Improvements

- Bumped ocean version to ^0.67.1


## 3.6.10 (2026-12-14)


### Features

- Enable self-hosted CloudFormation installationDocs for install modal embedded documentation.


## 3.6.9 (2026-12-13)


### Improvements

- Bumped ocean version to ^0.67.0


## 3.6.8 (2026-12-10)


### Improvements

- Bumped ocean version to ^0.66.6


## 3.6.7 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.5


## 3.6.6 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.4


## 3.6.5 (2026-12-09)


### Improvements

- Bumped ocean version to ^0.66.3


## 3.6.4 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.2


## 3.6.3 (2026-12-08)


### Improvements

- Bumped ocean version to ^0.66.1


## 3.6.2 (2026-12-03)


### Improvements

- Bumped ocean version to ^0.66.0


## 3.6.1 (2026-12-01)


### Improvements

- Bumped ocean version to ^0.65.1


## 3.6.0 (2026-11-30)


### Features

- Add support for syncing Amazon Bedrock AgentCore runtimes (`AWS::BedrockAgentCore::Runtime`), including optional tags and CloudTrail live events


## 3.5.14 (2026-11-30)


### Improvements

- Bumped ocean version to ^0.65.0


## 3.5.13 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.64.0


## 3.5.12 (2026-11-29)


### Improvements

- Bumped ocean version to ^0.63.2


## 3.5.11 (2026-11-26)


### Improvements

- Bumped ocean version to ^0.63.1


## 3.5.10 (2026-11-25)


### Improvements

- Bumped ocean version to ^0.63.0


## 3.5.9 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.4


## 3.5.8 (2026-11-24)


### Improvements

- Bumped ocean version to ^0.62.3


## 3.5.7 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.2


## 3.5.6 (2026-11-23)


### Improvements

- Bumped ocean version to ^0.62.1


## 3.5.5 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.62.0


## 3.5.4 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.8


## 3.5.3 (2026-11-19)


### Improvements

- Bumped ocean version to ^0.61.7


## 3.5.2 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.6


## 3.5.1 (2026-11-17)


### Improvements

- Bumped ocean version to ^0.61.5


## 3.5.0 (2026-11-16)


### Features

- Add support for syncing AWS EKS Nodegroups (`AWS::EKS::Nodegroup`), including CloudTrail live events


## 3.4.2 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.4


## 3.4.1 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.3


## 3.4.0 (2026-11-15)


### Features

- Expose Cloud Control custom resource kinds in port-app-config so any AWS Cloud Control supported type (for example AWS::IAM::Role) can be synced without a first-class integration kind


## 3.3.2 (2026-11-15)


### Improvements

- Bumped ocean version to ^0.61.2


## 3.3.1 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.1


## 3.3.0 (2026-11-12)


### Features

- Support live events from customer EventBridge rules that use an input transformer to send the resource type and identifier, enabling live events for custom Cloud Control kinds


## 3.2.10 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.61.0


## 3.2.9 (2026-11-12)


### Improvements

- Add a test connection probe description to the Cloud Control custom kind explaining that per-type service permissions are not verified


## 3.2.8 (2026-11-12)


### Improvements

- Bumped ocean version to ^0.60.0


## 3.2.7 (2026-11-11)


### Improvements

- Declare Cloud Control probe permissions (`cloudformation:ListResources`, `cloudformation:GetResource`) for custom kinds, so test connection can verify them once custom kinds are enabled


## 3.2.6 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.59.0


## 3.2.5 (2026-11-11)


### Improvements

- Bumped ocean version to ^0.58.4


## 3.2.4 (2026-11-09)


### Improvements

- Bumped ocean version to ^0.58.3


## 3.2.3 (2026-11-09)


### Improvements

- Add Cloud Control exporter and resync dispatch for custom AWS resource kinds (ListResources / GetResource, regional/global scope)


## 3.2.2 (2026-11-08)


### Improvements

- Bumped ocean version to ^0.58.2


## 3.2.1 (2026-11-05)


### Improvements

- Bumped ocean version to ^0.58.1


## 3.2.0 (2026-11-05)


### Features

- Added the opt-in `regionalBucketDiscovery` selector for `AWS::S3::Bucket`. When enabled, buckets are listed per region using the ListBuckets `BucketRegion` filter (limited to `regionPolicy` when set) and each bucket is processed through its own regional endpoint. Default behavior is unchanged.


## 3.1.23 (2026-11-04)


### Improvements

- Bumped ocean version to ^0.58.0


## 3.1.22 (2026-11-04)


### Improvements

- Add AWSCustomKindResourceConfig and selector models for Cloud Control custom kinds (not yet exposed in port-app-config)


## 3.1.21 (2026-11-03)


### Improvements

- Bumped ocean version to ^0.57.0


## 3.1.20 (2026-11-02)


### Improvements

- Bumped ocean version to ^0.56.5


## 3.1.19 (2026-11-01)


### Improvements

- Bumped ocean version to ^0.56.4


## 3.1.18 (2026-10-29)


### Improvements

- Bumped ocean version to ^0.56.3


## 3.1.17 (2026-10-26)


### Improvements

- Bumped ocean version to ^0.56.2


## 3.1.16 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.1


## 3.1.15 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.56.0


## 3.1.14 (2026-10-25)


### Improvements

- Bumped ocean version to ^0.55.6


## 3.1.13 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.5


## 3.1.12 (2026-10-22)


### Improvements

- Bumped ocean version to ^0.55.4


## 3.1.11 (2026-10-22)


### Bug Fixes

- Fixed GovCloud role assumption via web identity using the commercial STS endpoint instead of the partition-aware GovCloud region, causing InvalidIdentityToken failures.


## 3.1.10 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.3


## 3.1.9 (2026-10-21)


### Improvements

- Bumped ocean version to ^0.55.2


## 3.1.8 (2026-10-21)


### Bug Fixes

- Fix AWS::CodeDeploy::DeploymentGroup resync failing with 0 entities when ec2TagSet/onPremisesTagSet are present by typing them as objects to match the AWS API response shape


## 3.1.7 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.1


## 3.1.6 (2026-10-20)


### Improvements

- Bumped ocean version to ^0.55.0


## 3.1.5 (2026-10-20)


### Features

- Added account and region scopes (ordered by priority) to spec file for test connection visual enrichment


## 3.1.4 (2026-10-18)


### Improvements

- Bumped ocean version to ^0.54.1


## 3.1.3 (2026-10-13)


### Improvements

- Surface the underlying AWS authentication error in probe failure messages instead of a generic message.


## 3.1.2 (2026-10-13)


### Improvements

- Bumped ocean version to ^0.54.0


## 3.1.1 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.9


## 3.1.0 (2026-10-12)


### Features

- Enabled test connection so Port can run connection health probes for this integration.


## 3.0.13 (2026-10-12)


### Improvements

- Bumped ocean version to ^0.53.8


## 3.0.12 (2026-10-11)


### Improvements

- Add probe entrypoint and add iam typing extra from existing package


## 3.0.11 (2026-10-11)


### Improvements

- Bumped ocean version to ^0.53.7


## 3.0.10 (2026-10-08)


### Improvements

- Bumped ocean version to ^0.53.5


## 3.0.9 (2026-10-07)


### Improvements

- Bumped ocean version to ^0.53.4


## 3.0.8 (2026-10-06)


### Bug Fixes

- Bumped aiohttp to ^3.14.3 to fix CVE-2026-69244 (GHSA-cq5v-8q36-5273)


## 3.0.7 (2026-10-05)


### Improvements

- Bumped ocean version to ^0.53.3


## 3.0.6 (2026-10-04)


### Improvements

- Bumped ocean version to ^0.53.2


## 3.0.5 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.1


## 3.0.4 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.53.0


## 3.0.3 (2026-10-01)


### Improvements

- Bumped ocean version to ^0.52.5


## 3.0.2 (2026-09-29)


### Improvements

- Bumped ocean version to ^0.52.4


## 3.0.1 (2026-09-28)


### Improvements

- Bumped ocean version to ^0.52.3


## 3.0.0 (2026-09-24)


### Features

- Removed beta suffix from version number
- Renamed integration to be the main AWS integration
- Added support for self hosted installation method


## 2.28.2-beta (2026-09-23)


### Improvements

- Bumped ocean version to ^0.52.2


## 2.28.1-beta (2026-09-22)


### Improvements

- Bumped ocean version to ^0.52.1


## 2.28.0-beta (2026-09-22)


### Features

- Enable CloudTrail live events for all organizations, expose liveEventsApiKey in the spec, and turn on SaaS live events support.


## 2.27.0-beta (2026-09-17)


### Features

- Added live events support for CodeBuild build runs (including RetryBuild), CodeDeploy deployments, and CodePipeline pipeline executions via CloudTrail start/stop events. Build run live-event fetches now raise not-found when batch_get_builds omits the build instead of upserting an empty entity.


## 2.26.3-beta (2026-09-16)


### Improvements

- Bumped ocean version to ^0.52.0


## 2.26.2-beta (2026-09-15)


### Improvements

- Bumped ocean version to ^0.51.4


## 2.26.1-beta (2026-09-15)


### Bug Fixes

- Fix: AWS v3 integration now properly handles throttled API calls with retry logic and bounded concurrency (max 20 concurrent operations) to prevent silent entity count divergence


## 2.26.0-beta (2026-09-15)


### Features

- Added CloudTrail live events support for AWS::MemoryDB::User, AWS::CodeBuild::Project, and AWS::CodePipeline::Pipeline.


## 2.25.2-beta (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.3


## 2.25.1-beta (2026-09-14)


### Improvements

- Bumped ocean version to ^0.51.2


## 2.25.0-beta (2026-09-07)


### Features

- Add live events support for ECS Service and ECS Task Definition


## 2.24.5-beta (2026-09-07)


### Improvements

- Bumped ocean version to ^0.51.1


## 2.24.4-beta (2026-09-06)


### Bug Fixes

- Include ExtraContext on CloudTrail live-event delete payloads so custom port-app-config identifier mappings resolve on deletes, not just upserts.


## 2.24.3-beta (2026-09-06)


### Improvements

- Bumped ocean version to ^0.51.0


## 2.24.2-beta (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.11


## 2.24.1-beta (2026-09-06)


### Improvements

- Bumped ocean version to ^0.50.10


## 2.24.0-beta (2026-09-03)


### Features

- Add CloudTrail live events support for SES email identities and configuration sets.


## 2.23.1-beta (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.9


## 2.23.0-beta (2026-09-02)


### Features

- Add CloudTrail live events support for RDS DB clusters, SNS topics, SQS queues, EC2 instances, EC2 volumes, and ElastiCache clusters.


## 2.22.5-beta (2026-09-02)


### Improvements

- Bumped ocean version to ^0.50.8


## 2.22.4-beta (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.7


## 2.22.3-beta (2026-09-01)


### Improvements

- Bumped ocean version to ^0.50.6


## 2.22.2-beta (2026-08-31)


### Improvements

- Bumped ocean version to ^0.50.5


## 2.22.1-beta (2026-08-30)


### Improvements

- Bumped ocean version to ^0.50.4


## 2.22.0-beta (2026-08-30)


### Features

- Add CloudTrail live events for ECR repositories, ECS clusters, and EKS clusters


## 2.21.1-beta (2026-08-27)


### Improvements

- Bumped ocean version to ^0.50.2


## 2.21.0-beta (2026-08-26)


### Features

- Add CloudTrail live events support for DynamoDB tables and RDS DB instances.


## 2.20.16-beta (2026-08-26)


### Improvements

- Converted specs from yaml to json


## 2.20.15-beta (2026-08-26)


### Improvements

- Bumped ocean version to ^0.50.1


## 2.20.14-beta (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.1


## 2.20.13-beta (2026-08-24)


### Improvements

- Bumped ocean version to ^0.49.0


## 2.20.12-beta (2026-08-24)


### Improvements

- Bumped ocean version to ^0.48.13


## 2.20.11-beta (2026-08-18)


### Improvements

- Bumped ocean version to ^0.48.12


## 2.20.10-beta (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.10


## 2.20.9-beta (2026-08-17)


### Improvements

- Bumped ocean version to ^0.48.9


## 2.20.8-beta (2026-08-16)


### Improvements

- Bumped ocean version to ^0.48.8


## 2.20.7-beta (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.7


## 2.20.6-beta (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.6


## 2.20.5-beta (2026-08-13)


### Improvements

- Bumped ocean version to ^0.48.5


## 2.20.4-beta (2026-08-12)


### Bug Fixes

- Remove liveEventsApiKey from spec.yaml so it is not shown in the UI while live events are behind a feature flag


## 2.20.3-beta (2026-08-12)


### Improvements

- Bumped ocean version to ^0.48.4


## 2.20.2-beta (2026-08-11)


### Improvements

- Bumped ocean version to ^0.48.3


## 2.20.1-beta (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.2


## 2.20.0-beta (2026-08-10)


### Features

- Added AWS::SNS::Topic kind with topic attributes, delivery feedback, and optional tags support


## 2.19.3-beta (2026-08-10)


### Improvements

- Bumped ocean version to ^0.48.1


## 2.19.2-beta (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.10


## 2.19.1-beta (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.9


## 2.19.0-beta (2026-08-09)


### Features

- Added CloudTrail live events support for `AWS::S3::Bucket` and `AWS::Lambda::Function` kinds, enabled via the `AWS_V3_LIVE_EVENTS_ENABLED` organization feature flag.


## 2.18.7-beta (2026-08-09)


### Improvements

- Bumped ocean version to ^0.47.8


## 2.18.6-beta (2026-08-05)


### Improvements

- Bumped ocean version to ^0.47.7


## 2.18.5-beta (2026-08-04)


### Improvements

- Bumped ocean version to ^0.47.6


## 2.18.4-beta (2026-08-04)


### Improvements

- Bump poetry to 2.X with range


## 2.18.3-beta (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.4


## 2.18.2-beta (2026-08-03)


### Improvements

- Bumped ocean version to ^0.47.3


## 2.18.1-beta (2026-08-02)


### Improvements

- Added dict from kind to exporter metadata instead of needing to have an on_resync for each kind


## 2.18.0-beta (2026-07-31)


### Features

- Add support for AWS::SES::ConfigurationSet kind


## 2.17.0-beta (2026-07-30)


### Features

- Added DynamoDB Table support by fetching table metadata and tags concurrently per region, enabling customers to track table status, billing mode, item count, size, encryption type, and deletion protection directly in Port. Backup and PITR status is available as an optional action (`GetTableBackupStatusAction`).


## 2.16.12-beta (2026-07-30)


### Improvements

- Added support for AWS::SES::EmailIdentity kind resource


## 2.16.11-beta (2026-07-30)


### Improvements

- Bumped ocean version to ^0.47.2


## 2.16.10-beta (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.1


## 2.16.9-beta (2026-07-29)


### Improvements

- Bumped ocean version to ^0.47.0


## 2.16.8-beta (2026-07-29)


### Improvements

- Bumped ocean version to ^0.46.6


## 2.16.7-beta (2026-07-28)


### Improvements

- Bumped ocean version to ^0.46.5


## 2.16.6-beta (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.4


## 2.16.5-beta (2026-07-27)


### Improvements

- Improve "ADDING NEW KINDS" instructions


## 2.16.4-beta (2026-07-27)


### Improvements

- Bumped ocean version to ^0.46.3


## 2.16.3-beta (2026-07-26)


### Improvements

- Bumped ocean version to ^0.46.2


## 2.16.2-beta (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.1


## 2.16.1-beta (2026-07-23)


### Improvements

- Bumped ocean version to ^0.46.0


## 2.16.0-beta (2026-07-22)


### Improvements

- Internal data serialization models use Pydantic v2 instead of v1


## 2.15.24-beta (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.10


## 2.15.23-beta (2026-07-22)


### Improvements

- Bumped ocean version to ^0.45.8


## 2.15.22-beta (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.7


## 2.15.21-beta (2026-07-21)


### Improvements

- Bumped ocean version to ^0.45.6


## 2.15.20-beta (2026-07-21)


### Improvements

- Upgraded integration dependencies (#1)


## 2.15.19-beta (2026-07-20)


### Improvements

- Bumped ocean version to ^0.45.5


## 2.15.18-beta (2026-07-19)


### Improvements

- Bumped ocean version to ^0.45.4


## 2.15.17-beta (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.3


## 2.15.16-beta (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.2


## 2.15.15-beta (2026-07-16)


### Improvements

- Bumped ocean version to ^0.45.1


## 2.15.14-beta (2026-07-15)


### Improvements

- Bumped ocean version to ^0.45.0


## 2.15.13-beta (2026-07-15)


### Improvements

- Bumped ocean version to ^0.44.14


## 2.15.12-beta (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.13


## 2.15.11-beta (2026-07-14)


### Improvements

- Bumped ocean version to ^0.44.12


## 2.15.10-beta (2026-07-13)


### Improvements

- Bumped ocean version to ^0.44.11


## 2.15.9-beta (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.10


## 2.15.8-beta (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.9


## 2.15.7-beta (2026-07-12)


### Improvements

- Bumped ocean version to ^0.44.8


## 2.15.6-beta (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.7


## 2.15.5-beta (2026-07-08)


### Improvements

- Bumped ocean version to ^0.44.6


## 2.15.4-beta (2026-07-07)


### Improvements

- Supported account_role_arns in partition extraction


## 2.15.3-beta (2026-07-05)


### Improvements

- Added static examples


## 2.15.2-beta (2026-07-05)


### Improvements

- Added missing/fixed existing internal examples


## 2.15.1-beta (2026-07-05)


### Improvements

- Typing for models uses new syntax rather than the deprecated format


## 2.15.0-beta (2026-07-02)


### Improvements

- Added support for GovCloud environments


## 2.14.3-beta (2026-07-02)


### Improvements

- Bumped ocean version to ^0.44.5


## 2.14.2-beta (2026-07-01)


### Improvements

- Fixed typo in alias kwarg which caused ExportedEnvironmentVariables field in CodeBuild Build Run to not be ingested properly


## 2.14.1-beta (2026-06-30)


### Improvements

- Bumped ocean version to ^0.44.4


## 2.14.0-beta (2026-06-29)


### Improvements

- Added support for AWS::CodeDeploy::DeploymentTarget resource kind, enabling ingestion of CodeDeploy Deployment Targets into the Port catalog


## 2.13.0-beta (2026-06-29)


### Improvements

- Added support for AWS::CodePipeline::ActionExecution resource kind, enabling ingestion of CodePipeline Action Executions into the Port catalog


## 2.12.0-beta (2026-06-28)


### Improvements

- Added support for AWS::CodePipeline::PipelineExecution resource kind, enabling ingestion of CodePipeline Pipeline Executions into the Port catalog


## 2.11.3-beta (2026-06-28)


### Improvements

- Optimized the shared `ResourceBuilder` (used by all AWS kinds, notably the property-heavy `AWS::EC2::Instance`) to remove redundant per-resource work: it no longer instantiates and discards an empty default `Properties` model, now validates `Properties` exactly once by constructing the resource model in a single pass, and replaces the per-resource JSON serialize/deserialize round-trip with an in-place dict conversion (only non-JSON-native leaves are rewritten). Output is byte-for-byte identical.


## 2.11.2-beta (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.3


## 2.11.1-beta (2026-06-28)


### Improvements

- Bumped ocean version to ^0.44.2


## 2.11.0-beta (2026-06-25)


### Improvements

- Added support for AWS::CodePipeline::Stage resource kind, enabling ingestion of CodePipeline Stages into the Port catalog


## 2.10.0-beta (2026-06-25)


### Improvements

- Added support for AWS::CodeDeploy::Deployment resource kind, enabling ingestion of CodeDeploy Deployment into the Port catalog


## 2.9.4-beta (2026-06-25)


### Improvements

- Added base (and used in CodePipeline) to allow for Action merge by id rather than index


## 2.9.3-beta (2026-06-25)


### Improvements

- Bumped ocean version to ^0.44.1


## 2.9.2-beta (2026-06-25)


### Improvements

- All Pydantic imports modified to v1 in order to allow for gradual migration to v2


## 2.9.1-beta (2026-06-22)


### Improvements

- Bumped ocean version to ^0.43.19


## 2.9.0-beta (2026-06-17)


### Features

- Added support for AWS::CodeDeploy::Deployment Group resource kind, enabling ingestion of CodeDeploy Deployment Groups into the Port catalog


## 2.8.0-beta (2026-06-17)


### Features

- Added support for AWS::CodePipeline::Action resource kind, enabling ingestion of CodePipeline Actions into the Port catalog


## 2.7.0-beta (2026-06-17)


### Features

- Added support for AWS::CodePipeline::Pipeline resource kind, enabling ingestion of CodePipeline Pipelines into the Port catalog


## 2.6.0-beta (2026-06-17)


### Features

- Added support for AWS::CodeDeploy::Application resource kind, enabling ingestion of CodeDeploy Applications into the Port catalog


## 2.5.4-beta (2026-06-16)


### Bug Fixes

- Fixed silent index-shift in concurrent action result merging that caused enrichment data (tags, encryption, etc.) to be applied to the wrong AWS resource when one resource's API call returned a recoverable error. All recoverable-skip paths in S3, SQS, RDS, Lambda, Organizations, and the shared `execute_concurrent_aws_operations` helper (used by ECR, ECS, EC2) now preserve list alignment via an empty placeholder.


## 2.5.3-beta (2026-06-16)


### Improvements

- Base Action class Generic had variable name override fixed, should now properly identify typing


## 2.5.2-beta (2026-06-15)


### Improvements

- Added ruff ignore on unused imports in __init__ files to remove the need for __all__


## 2.5.1-beta (2026-06-15)


### Improvements

- Bumped ocean version to ^0.43.18


## 2.5.0-beta (2026-06-15)


### Features

- Added support for AWS::CodeBuild::Build Run resource kind, enabling ingestion of CodeBuild Build Runs into the Port catalog


## 2.4.1-beta (2026-06-15)


### Improvements

- Base Action class uses Generic[T] instead of list[Any] for typing, enabling more efficient data handling


## 2.4.0-beta (2026-06-11)


### Features

- Added support for AWS::CodeBuild::Project resource kind, enabling ingestion of CodeBuild projects into the Port catalog


## 2.3.1-beta (2026-06-11)


### Improvements

- Bumped ocean version to ^0.43.17


## 2.3.0-beta (2026-06-10)


### Features

- Extended `ouId` to support multiple AWS Organizational Units via comma-separated values (e.g. `ou-abc,ou-def`).


## 2.2.42-beta (2026-06-09)


### Improvements

- Bumped ocean version to ^0.43.16


## 2.2.41-beta (2026-06-07)


### Improvements

- Bumped ocean version to ^0.43.15


## 2.2.40-beta (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.14


## 2.2.39-beta (2026-06-03)


### Improvements

- Bumped ocean version to ^0.43.13


## 2.2.38-beta (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.12


## 2.2.37-beta (2026-06-02)


### Improvements

- Bumped ocean version to ^0.43.11


## 2.2.36-beta (2026-06-01)


### Improvements

- Bumped ocean version to ^0.43.10


## 2.2.35-beta (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.9


## 2.2.34-beta (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.8


## 2.2.33-beta (2026-05-31)


### Features

- Added support for AWS::MSK::ServerlessCluster resource kind, enabling ingestion of MSK serverless clusters into the Port catalog with attributes such as cluster state, creation time, VPC configuration, client authentication, and tags.


## 2.2.32-beta (2026-05-31)


### Features

- Added support for AWS::RDS::DBCluster resource kind, enabling ingestion of Aurora and multi-AZ RDS cluster entities into the Port catalog with attributes such as cluster members, engine mode, writer/reader endpoints, availability zones, and encryption settings.


## 2.2.31-beta (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.7


## 2.2.30-beta (2026-05-31)


### Features

- Added support for `AWS::MemoryDB::User` resource kind, enabling ingestion of MemoryDB users into the Port catalog with attributes such as status, access string, ACL names, authentication mode, and optional tags via `ListTagsForMemoryDbUserAction`.


## 2.2.29-beta (2026-05-31)


### Improvements

- Bumped ocean version to ^0.43.6


## 2.2.28-beta (2026-05-29)


### Improvements

- Bumped ocean version to ^0.43.4


## 2.2.27-beta (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.3


## 2.2.26-beta (2026-05-28)


### Improvements

- Bumped ocean version to ^0.43.2


## 2.2.25-beta (2026-05-26)


### Improvements

- Bumped ocean version to ^0.43.1


## 2.2.24-beta (2026-05-26)


### Bug Fixes

- Added `State` field to `AccountProperties` and changed `extra` to `allow` so AWS Organizations accounts are ingested correctly when the new `State` field (introduced Sept 2025) is present alongside the deprecated `Status` field


## 2.2.23-beta (2026-05-26)


### Bug Fixes

- Fixed ARN validation in Organizations strategy to support AWS GovCloud (`arn:aws-us-gov:iam::`) and China (`arn:aws-cn:iam::`) partitions, which were previously rejected by a hardcoded commercial-partition prefix check. Also fixed role ARN construction to preserve the correct partition when building member account role ARNs.


## 2.2.22-beta (2026-05-25)


### Improvements

- Bumped ocean version to ^0.43.0


## 2.2.21-beta (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.11


## 2.2.20-beta (2026-05-25)


### Improvements

- Added explicit Literal kind definitions per AWS resource kind


## 2.2.19-beta (2026-05-25)


### Improvements

- Bumped ocean version to ^0.42.10


## 2.2.18-beta (2026-05-24)


### Improvements

- Bumped ocean version to ^0.42.9


## 2.2.17-beta (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.8


## 2.2.16-beta (2026-05-21)


### Improvements

- Bumped ocean version to ^0.42.7


## 2.2.15-beta (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.6


## 2.2.14-beta (2026-05-19)


### Improvements

- Bumped ocean version to ^0.42.5


## 2.2.13-beta (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.4


## 2.2.12-beta (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.3


## 2.2.11-beta (2026-05-17)


### Improvements

- Bumped ocean version to ^0.42.2


## 2.2.10-beta (2026-05-17)


### Bug Fixes

- Update docs embed link to match install path


## 2.2.9-beta (2026-05-17)


### Features

- Added support for MSK (Amazon Managed Streaming for Apache Kafka) clusters


## 2.2.8-beta (2026-05-17)


### Features

- Added support for AWS::ElastiCache::Cluster kind to sync ElastiCache clusters (Redis and Memcached) with optional tag enrichment via ListTagsForResourceAction


## 2.2.7-beta (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.1


## 2.2.6-beta (2026-05-14)


### Improvements

- Bumped ocean version to ^0.42.0


## 2.2.5-beta (2026-05-13)


### Improvements

- Bumped ocean version to ^0.41.9


## 2.2.4-beta (2026-05-12)


### Improvements

- Bumped ocean version to ^0.41.8


## 2.2.3-beta (2026-05-07)


### Improvements

- Bumped ocean version to ^0.41.7


## 2.2.2-beta (2026-05-04)


### Improvements

- Introduce `CREDENTIAL_PROVIDER_PRIORITY` environment variable, allowing users to customize and control the priority order in which AWS credential providers are selected for authentication.


## 2.2.1-beta (2026-04-26)


### Features

- Added support for `AWS::EC2::Volume` (Elastic Block Store) as a new resource kind.


## 2.2.0-beta (2026-04-23)


### Features

- Added support to fetch resources exclusively from a user-specified AWS Organization Unit (OU), allowing targeted account discovery.

### Improvements

- Updated account activity checks to use the `State` property instead of `Status`, in preparation for AWS deprecating the `Status` field on September 9, 2026.


## 2.1.86-beta (2026-04-30)


### Improvements

- Bumped ocean version to ^0.41.6


## 2.1.85-beta (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 2.1.84-beta (2026-04-29)


### Improvements

- Bumped ocean version to ^0.41.5


## 2.1.83-beta (2026-04-24)


### Features

- Added support for AWS::ECS::TaskDefinition resource kind, enabling ingestion of ECS task definitions into the Port catalog with attributes such as container definitions, CPU, memory, network mode, and IAM roles.


## 2.1.82-beta (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.4


## 2.1.81-beta (2026-04-23)


### Improvements

- Bumped ocean version to ^0.41.3


## 2.1.80-beta (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.2


## 2.1.79-beta (2026-04-21)


### Improvements

- Bumped ocean version to ^0.41.1


## 2.1.78-beta (2026-04-20)


### Improvements

- Bumped ocean version to ^0.41.0


## 2.1.77-beta (2026-04-16)


### Improvements

- Bumped ocean version to ^0.40.7


## 2.1.76-beta (2026-04-15)


### Improvements

- Bumped ocean version to ^0.40.6


## 2.1.75-beta (2026-04-12)


### Improvements

- Bumped ocean version to ^0.40.5


## 2.1.74-beta (2026-04-09)


### Improvements

- Bumped ocean version to ^0.40.4


## 2.1.73-beta (2026-04-08)


### Improvements

- Bumped ocean version to ^0.40.3


## 2.1.72-beta (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.2


## 2.1.71-beta (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.1


## 2.1.70-beta (2026-04-06)


### Improvements

- Bumped ocean version to ^0.40.0


## 2.1.69-beta (2026-04-06)


### Improvements

- Bumped ocean version to ^0.39.1


## 2.1.68-beta (2026-04-05)


### Improvements

- Bumped ocean version to ^0.39.0


## 2.1.67-beta (2026-03-31)


### Bug Fixes

- Bumped `aioboto3` to `^15.5.0`, `aiobotocore` to `^2.25.0`, `types-aiobotocore` to `^2.25.0`, and added `aiohttp` `^3.13.4` to resolve security vulnerability in transitive dependency `aiohttp`


## 2.1.66-beta (2026-03-30)


### Improvements

- Bumped ocean version to ^0.38.27


## 2.1.65-beta (2026-03-25)


### Improvements

- Bumped ocean version to ^0.38.24


## 2.1.64-beta (2026-03-24)


### Improvements

- Bumped ocean version to ^0.38.23


## 2.1.63-beta (2026-03-22)


### Improvements

- Bumped ocean version to ^0.38.22


## 2.1.62-beta (2026-03-19)


### Improvements

- Bumped ocean version to ^0.38.21


## 2.1.61-beta (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.20


## 2.1.60-beta (2026-03-17)


### Improvements

- Bumped ocean version to ^0.38.19


## 2.1.59-beta (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.18


## 2.1.58-beta (2026-03-16)


### Improvements

- Bumped ocean version to ^0.38.17


## 2.1.57-beta (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.16


## 2.1.56-beta (2026-03-15)


### Improvements

- Bumped ocean version to ^0.38.14


## 2.1.55-beta (2026-03-12)


### Improvements

- Bumped ocean version to ^0.38.12


## 2.1.54-beta (2026-03-11)


### Improvements

- Bumped ocean version to ^0.38.11


## 2.1.53-beta (2026-03-10)


### Improvements

- Bumped ocean version to ^0.38.10


## 2.1.52-beta (2026-03-09)


### Improvements

- Bumped ocean version to ^0.38.9


## 2.1.51-beta (2026-03-08)


### Improvements

- Bumped ocean version to ^0.38.7


## 2.1.50-beta (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.6


## 2.1.49-beta (2026-03-03)


### Improvements

- Bumped ocean version to ^0.38.5


## 2.1.48-beta (2026-03-02)


### Improvements

- Bumped ocean version to ^0.38.4


## 2.1.47-beta (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.3


## 2.1.46-beta (2026-03-01)


### Improvements

- Bumped ocean version to ^0.38.2


## 2.1.45-beta (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.1


## 2.1.44-beta (2026-02-26)


### Improvements

- Bumped ocean version to ^0.38.0


## 2.1.43-beta (2026-02-25)


### Improvements

- Bumped ocean version to ^0.37.3


## 2.1.42-beta (2026-02-24)


### Improvements

- Bumped ocean version to ^0.37.2


## 2.1.41-beta (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.1


## 2.1.40-beta (2026-02-22)


### Improvements

- Bumped ocean version to ^0.37.0


## 2.1.39-beta (2026-02-17)


### Improvements

- Bumped ocean version to ^0.36.0


## 2.1.38-beta (2026-02-17)


### Improvements

- Bumped ocean version to ^0.35.8


## 2.1.37-beta (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.7


## 2.1.36-beta (2026-02-15)


### Improvements

- Bumped ocean version to ^0.35.6


## 2.1.35-beta (2026-02-12)


### Improvements

- Bumped ocean version to ^0.35.5


## 2.1.34-beta (2026-02-10)


### Bug Fixes

- Fixed _valid_arns accumulation across resyncs by resetting state at the start of healthcheck() in both MultiAccountHealthCheckMixin and OrganizationsHealthCheckMixin


## 2.1.33-beta (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.4


## 2.1.32-beta (2026-02-02)


### Improvements

- Bumped ocean version to ^0.35.3


## 2.1.31-beta (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.1


## 2.1.30-beta (2026-02-01)


### Improvements

- Bumped ocean version to ^0.35.0


## 2.1.29-beta (2026-01-29)


### Improvements

- Bumped ocean version to ^0.34.0


## 2.1.28-beta (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.1


## 2.1.27-beta (2026-01-27)


### Improvements

- Bumped ocean version to ^0.33.0


## 2.1.26-beta (2026-01-26)


### Improvements

- Bumped ocean version to ^0.32.17


## 2.1.25-beta (2026-01-22)


### Improvements

- Bumped ocean version to ^0.32.16


## 2.1.24-beta (2026-01-21)


### Improvements

- Bumped ocean version to ^0.32.15


## 2.1.23-beta (2026-01-20)


### Improvements

- Bumped ocean version to ^0.32.14


## 2.1.22-beta (2026-01-16)


### Improvements

- Bumped ocean version to ^0.32.13


## 2.1.21-beta (2026-01-15)


### Improvements

- Bumped ocean version to ^0.32.12


## 2.1.20-beta (2026-01-14)


### Improvements

- Bumped ocean version to ^0.32.11


## 2.1.19-beta (2026-01-11)


### Improvements

- Bumped ocean version to ^0.32.10


## 2.1.18-beta (2026-01-06)


### Improvements

- Moved AWS account strategy initialization to `@ocean.on_resync_start()` hook via `initialize_aws_account_sessions()` function
- Added `@ocean.on_resync_complete()` hook to clear AWS account sessions via `clear_aws_account_sessions()` function, ensuring complete memory cleanup after each resync
- Standardized error handling: healthcheck methods now raise `AWSSessionError` instead of returning `False` for consistent error propagation


## 2.1.17-beta (2025-12-24)


### Improvements

- Bumped ocean version to ^0.32.9


## 2.1.16-beta (2025-12-23)


### Improvements

- Bumped ocean version to ^0.32.8


## 2.1.15-beta (2025-12-22)


### Improvements

- Bumped ocean version to ^0.32.7


## 2.1.14-beta (2025-12-18)


### Improvements

- Bumped ocean version to ^0.32.5


## 2.1.13-beta (2025-12-16)


### Improvements

- Bumped ocean version to ^0.32.4


## 2.1.12-beta (2025-12-15)


### Improvements

- Bumped ocean version to ^0.32.3


## 2.1.11-beta (2025-12-14)


### Improvements

- Bumped ocean version to ^0.32.2


## 2.1.10-beta (2025-12-10)


### Improvements

- Bumped ocean version to ^0.32.1


## 2.1.9-beta (2025-12-09)


### Improvements

- Bumped ocean version to ^0.32.0


## 2.1.8-beta (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.7


## 2.1.7-beta (2025-12-09)


### Improvements

- Bumped ocean version to ^0.31.6


## 2.1.6-beta (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.4


## 2.1.5-beta (2025-12-08)


### Improvements

- Bumped ocean version to ^0.31.3


## 2.1.4-beta (2025-12-07)


### Improvements

- Bumped ocean version to ^0.31.2


## 2.1.3-beta (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.1


## 2.1.2-beta (2025-12-04)


### Improvements

- Bumped ocean version to ^0.31.0


## 2.1.1-beta (2025-12-03)


### Improvements

- Bumped ocean version to ^0.30.7


## 2.1.0-beta (2025-11-30)


### Features

- Added new ECR repository exporter feature.


## 2.0.18-beta (2025-12-01)


### Improvements

- Bumped ocean version to ^0.30.6


## 2.0.17-beta (2025-11-27)


### Improvements

- Bumped ocean version to ^0.30.5


## 2.0.16-beta (2025-11-26)


### Improvements

- Bumped ocean version to ^0.30.4


## 2.0.15-beta (2025-11-25)


### Improvements

- Bumped ocean version to ^0.30.3


## 2.0.14-beta (2025-11-24)


### Improvements

- Bumped ocean version to ^0.30.2


## 2.0.13-beta (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.1


## 2.0.12-beta (2025-11-23)


### Improvements

- Bumped ocean version to ^0.30.0


## 2.0.11-beta (2025-11-23)


### Improvements

- Bumped ocean version to ^0.29.10


## 2.0.10-beta (2025-11-20)


### Improvements

- Bumped ocean version to ^0.29.9


## 2.0.9-beta (2025-11-19)


### Improvements

- Bumped ocean version to ^0.29.8


## 2.0.8-beta (2025-11-18)


### Improvements

- Bumped ocean version to ^0.29.7


## 2.0.7-beta (2025-11-17)


### Bug Fixes

- Fixed bug where `LambdaFunctionProperties.Tags` was incorrectly defined as a list of dictionaries. It is now a dictionary type, which correctly represents AWS Lambda Tags structure.


## 2.0.6-beta (2025-11-17)


### Improvements

- Bumped ocean version to ^0.29.6


## 2.0.5-beta (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.5


## 2.0.4-beta (2025-11-10)


### Improvements

- Bumped ocean version to ^0.29.4


## 2.0.3-beta (2025-11-09)


### Improvements

- Bumped starlette version to 0.49.3


## 2.0.2-beta (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.3


## 2.0.1-beta (2025-11-09)


### Improvements

- Bumped ocean version to ^0.29.2


## 2.0.0-beta (2025-11-06)


### Improvements

- Updated default resources to include the following kinds, aligning integration defaults with product requirements:
  - AWS::Account::Info
  - AWS::S3::Bucket
  - AWS::EC2::Instance
  - AWS::ECS::Cluster
- Updated action names and definitions to align more closely with AWS standards for easier identification and clarity.


## 1.4.13-beta (2025-11-06)


### Improvements

- Bumped ocean version to ^0.29.1


## 1.4.12-beta (2025-11-04)


### Improvements

- Bumped ocean version to ^0.29.0


## 1.4.11-beta (2025-11-02)


### Improvements

- Bumped ocean version to ^0.28.19


## 1.4.10-beta (2025-10-27)


### Improvements

- Bumped ocean version to ^0.28.18


## 1.4.9-beta (2025-10-26)


### Improvements

- Bumped ocean version to ^0.28.17


## 1.4.8-beta (2025-10-26)


### Improvements

- Move aws-v3 integration from stable to beta


## 1.4.7 (2025-10-21)


### Improvements

- Bumped ocean version to ^0.28.16


## 1.4.6 (2025-10-20)


### Improvements

- Bumped ocean version to ^0.28.15


## 1.4.5 (2025-10-20)


### Improvements

- Move aws-v3 integration from beta to stable


## 1.4.4-beta (2025-10-15)


### Improvements

- Bumped ocean version to ^0.28.14


## 1.4.3-beta (2025-10-08)


### Improvements

- Improved resync resilience and observability for multi-account scenarios.


## 1.4.2-beta (2025-10-06)


### Features

- Add support for AWS::SQS::Queue Kind


## 1.4.1-beta (2025-10-06)


### Features

- Add support for AWS::ECS::Service Kind


## 1.4.0-beta (2025-10-06)


### Features

- Added support for Lambda Function.


## 1.3.9-beta (2025-10-01)


### Features

- Added support for RDS DB Instance.


## 1.3.8-beta (2025-10-01)


### Features

- Added support for EKS Cluster.


## 1.3.7-beta (2025-09-30)


### Improvements

- Bumped ocean version to ^0.28.12


## 1.3.6-beta (2025-09-28)


### Bug Fixes

- Fixed a bug in the AWS Organization Account kind where the title property was incorrectly set to use "AccountName" instead of the correct "Name" property.


## 1.3.5-beta (2025-09-28)


### Improvements

- Bumped ocean version to ^0.28.11


## 1.3.4-beta (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.9


## 1.3.3-beta (2025-09-25)


### Improvements

- Bumped ocean version to ^0.28.8


## 1.3.2-beta (2025-09-18)


### Improvements

- Add docs and installation docs to the integration


## 1.3.1-beta (2025-09-17)


### Improvements

- Improve runtime complexity by processing accessible accounts concurrently


## 1.3.0-beta (2025-09-17)


### Features

- Add support for AWS::Organizations::Account Kind


## 1.2.2-beta (2025-09-17)


### Improvements

- Bumped ocean version to ^0.28.7


## 1.2.1-beta (2025-09-16)


### Improvements

- Bumped ocean version to ^0.28.5


## 1.2.0-beta (2025-09-09)


### Features

- Add support for AWS::Account:Info Kind

### Improvements

- Relate Existing resources to Account


## 1.1.2-beta (2025-09-10)


### Improvements

- Bumped ocean version to ^0.28.4


## 1.1.1-beta (2025-09-09)


### Features

- Add support for AWS::ECS:Cluster Kind


## 1.1.0-beta (2025-09-09)


### Features

- Add support for AWS::EC2:Instance Kind


## 1.0.4-beta (2025-09-07)


### Bug Fixes

- Removed unused and unimplemented properties from the S3 Bucket Default models.

### Improvements

- Refactored the architecture to natively support actions that operate on multiple identifiers.
- Introduced the ExtraContext property to store enrichment data separately, ensuring that models remain compliant with CloudFormation template requirements.
- Restricted S3 blueprints and mapping to include only the default action properties, ensuring consistency and removing any extraneous or unused fields.


## 1.0.3-beta (2025-09-08)


### Improvements

- Bumped ocean version to ^0.28.3


## 1.0.2-beta (2025-09-03)


### Features

- Added Support S3 Exporter


## 1.0.1-beta (2025-09-01)


### Improvements

- Renamed integration to AWS Hosted by Port
- Add disableDefaultInstallationMethods to the integration


## 1.0.0-beta (2025-08-31)


### Features

- Breaking changes: accountRoleArn -> accountRoleArns
- accountRoleArn is now used for both multi-account (using organizations) and single-account modes
- accountRoleArns is now used for multi-account mode for direct arn access


## 0.3.7-beta (2025-08-28)


### Improvements

- Add saas enabled to the integration


## 0.3.6-beta (2025-08-28)


### Improvements

- Publish aws-v3 initial version for closed beta


## 0.3.6-dev (2025-08-28)


### Improvements

- Bumped ocean version to ^0.28.2


## 0.3.5-dev (2025-08-27)


### Improvements

- Bumped ocean version to ^0.28.1


## 0.3.4-dev (2025-08-26)


### Improvements

- Add use_organizations flag to the integration


## 0.3.3-dev (2025-08-25)


### Improvements

- Bumped ocean version to ^0.28.0


## 0.3.2-dev (2025-08-24)


### Improvements

- Bumped ocean version to ^0.27.10


## 0.3.1-dev (2025-08-20)


### Improvements

- Bumped ocean version to ^0.27.9


## 0.3.0-dev (2025-08-19)


### Features

- Add support for AWS Organizations


## 0.2.10-dev (2025-08-18)


### Improvements

- Bumped ocean version to ^0.27.8


## 0.2.9-dev (2025-08-17)


### Improvements

- Bumped ocean version to ^0.27.7


## 0.2.8-dev (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.6


## 0.2.7-dev (2025-08-13)


### Improvements

- Bumped ocean version to ^0.27.5


## 0.2.6-dev (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.3


## 0.2.5-dev (2025-08-11)


### Improvements

- Bumped ocean version to ^0.27.2


## 0.2.4-dev (2025-08-07)


### Improvements

- Bumped ocean version to ^0.27.1


## 0.2.3-dev (2025-08-05)


### Improvements

- Bumped ocean version to ^0.27.0


## 0.2.2-dev (2025-08-04)


### Improvements

- Bumped ocean version to ^0.26.3


## 0.2.1-dev (2025-08-03)


### Improvements

- Bumped ocean version to ^0.26.2


## 0.2.0-dev (2025-07-20)


### Improvements

- Add assume role with web identity provider


## 0.1.2-dev (2025-07-20)


### Improvements

- Bumped ocean version to ^0.26.1


## 0.1.1-dev (2025-07-16)


### Bug Fixes

- Patch `ResyncStrategyFactory.create` in single-account and multi-account session tests to ensure full test isolation. This fixes test flakiness caused by reliance on global state and real factory logic in `TestGetAllAccountSessions` (in `test_session_factory.py`).


## 0.1.0-dev (2025-07-09)


### Features

- Introduced support for both multi-account and single-account resync strategies.
- Enabled authentication using static credentials and IAM roles.
- Removed the requirement for organization/root account-level permissions.

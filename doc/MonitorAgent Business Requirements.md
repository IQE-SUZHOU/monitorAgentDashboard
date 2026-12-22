# MonitorAgent Business Requirements

|Document Attribute|Content|
|---|---|
|Project Name|MonitorAgent|
|Owning Team|LAI\-A / IQE|
|Document Version|V1\.0 Draft|
|Date Written|2026\-12\-16|
|Document Status|Internal review draft · includes MVP requirements and acceptance criteria|
|Primary Business|RSL Daily CI|
|Partner Team|LAI\-C|
|Target Users|IQE test engineers|



**Review focus** · Confirm the initial monitoring scope, the counting rules for reruns and missing runs, the data delivery approach for Teams A and C, and the acceptance samples\. Chapter 4 lists the scope of each release, Chapter 5 compares the first release with the long\-term process, and Chapter 10 explains how to reconcile historical samples and verify Agent accuracy\.



## 1\. Project Background



### 1\.1 Business Background



The IQE team is responsible for checking and analyzing RSL daily CI test results, tracking issues, and supporting test reports\.



Each day, different Branches produce different Jenkins Triggers\. Each Trigger can launch a large number of downstream Jenkins Jobs, covering different GPUs, OSes, Kernels, test plans, and run environments\.



Today, IQE engineers must do the following work manually:



1. Check the test execution status of each Branch\.

2. Confirm whether the expected Jenkins Jobs were triggered normally\.

3. Check the actual results of Jobs and Testcases\.

4. Read failure logs and determine the cause of failure\.

5. Query historical Bugs and Known Issues in Azure DevOps\.

6. Judge whether a failure is a new Regression\.

7. Adjust business rulings such as Blocking and Non\-blocking\.

8. Verify the final test statistics and support test report generation\.

As test volume grows, the cost of manual analysis and the amount of duplicated work keep increasing\.



### 1\.2 Current Business References



|Resource|Reference content|
|---|---|
|[RSL \& NOI IQE](https://amd.atlassian.net/wiki/spaces/LNXCQE/pages/1629134434/RSL NOI IQE)|IQE business background|
|[Daily NOI Testing](https://amd.atlassian.net/wiki/spaces/LNXCQE/pages/2102954687/Daily NOI Testing)|Daily testing and result review process|
|[Jarvis IQE Report](https://jarvis/linux-iqe-ai-report)|Dashboard, test triage, and reporting business|
|[Azure RSL and NOI](https://amdgpu.visualstudio.com/Linux/_sprints/taskboard/RSL and NOI/Linux/RSL and NOI sprint/Sprint 2026.11)|Historical issues and Bug management|
|[Proposal on LAI A/C Division of Work](https://tcn281zp606c.feishu.cn/wiki/GoP3wKThGigs9KklYJCccjCDnUe)|Team A and Team C responsibilities and delivery direction|



## 2\. Current Business Pain Points



|ID|Business pain point|Impact|MVP approach|
|---|---|---|---|
|P01|Test results are scattered across multiple Branches and Triggers|Manual inspection easily misses runs|Automatically discover test batches for each branch and show execution progress in one place|
|P02|A Trigger succeeds while downstream Jobs have anomalies|Hard to grasp the real test status quickly|Present Trigger status, downstream build results, and case statistics separately|
|P03|Large numbers of repeated failures require reading logs one by one|Analysis takes too long|The Agent extracts key logs and gives a failure summary, rationale, and first\-check suggestion for each item|
|P04|Known Issues must be queried and matched manually|Already known issues are analyzed again|Provide failure evidence; IQE keeps checking Tickets manually|
|P05|Hardware, network, and environment issues are mixed in with product failures|Distorts the judgement of test quality|Record Jenkins execution anomalies and case failures separately, and state likely causes and missing evidence|
|P06|New Regressions are hard to spot quickly|Important issues may be buried|Store case history for IQE to query and compare|
|P07|Blocking rulings require manual adjustment|Adds IQE review workload|IQE keeps the existing process for rulings; the Agent provides technical analysis only|
|P08|Raw test statistics differ from the report's business statistics|IQE must reconcile raw results with reviewed statistics item by item|Deliver raw statistics; review adjustments are recorded separately in the existing reporting process|
|P09|Historical manual analysis experience is hard to reuse|The same issues are investigated repeatedly|Keep every Agent analysis and its evidence; manual feedback is deferred to later releases|
|P10|Statistics for reruns, missing runs, and incomplete tasks are complex|Can cause double counting or wrong conclusions|Check coverage against the test plan, keep every run, and count the latest result per configuration|
|P11|Historical runs and analysis results are scattered|Hard to check the environment and result of the previous run of the same case|Store passed, failed, and skipped records in the database together with their analysis and evidence|



## 3\. Project Goals



MonitorAgent aims to improve how efficiently the IQE team monitors, analyzes, and reviews RSL CI test results\.



The core goals are:



- Automatically monitor multiple Branches and Triggers\.

- Obtain complete, accurate, and traceable Jenkins test results\.

- Automatically analyze Jenkins and Testcase anomalies\.

- Aggregate failures that share similar error characteristics\.

- Intelligently match Known Issues\.

- Help identify potential Regressions\.

- Provide IQE with explainable review recommendations\.

- Provide structured data for the Team C Dashboard\.

### 3\.1 MVP Delivery Goals



**First\-release goal** · Team A delivers complete execution records and item\-by\-item failure analysis for a batch of real RSL tests\. Team C uses this to present the test overview and anomaly details, and IQE can check the raw evidence directly\. Team A extracts real failure records and compares them with IQE review conclusions to measure the Agent's failure classification accuracy\.



The first version of MonitorAgent should let an IQE engineer open the Dashboard each day and answer five questions:



1. Which Branches ran tests today?

2. Which Jobs ran under each Trigger, and what were their results?

3. Which Jobs or Testcases showed anomalies?

4. What failure causes did the Agent identify?

5. Where are the corresponding raw logs, and what should be checked next?

## 4\. Product Version Plan



|Phase|Delivery goal|
|---|---|
|MVP|Reproduce the execution status of each test batch, explain every failure, and provide verifiable evidence|
|V1\.1|Use historical runs and existing Tickets to reduce duplicate investigation and identify suspected regressions|
|V2\.0|Assist IQE with review, adjustment of business rulings, and Promotion risk assessment|



### Feature Modules and Delivery Versions



✅ marks the release in which the feature is recommended for first delivery\. Known Issue matching and similar\-failure aggregation are already planned for later iterations; the detailed V1\.1 and V2\.0 plans are for review\.



|Feature module|MVP|V1\.1|V2\.0|
|---|---|---|---|
|Multi\-Branch monitoring|✅|||
|Trigger auto\-discovery|✅|||
|Downstream Job association|✅|||
|Build status collection|✅|||
|Testcase result collection|✅|||
|Rerun detection and deduplication|✅|||
|Database storage and case history queries|✅|||
|Jenkins anomaly analysis|✅|||
|Testcase failure analysis|✅|||
|Agent failure classification|✅|||
|Raw evidence and troubleshooting suggestions|✅|||
|Basic failure statistics|✅|||
|Team C data interface|✅|||
|Validate Agent accuracy|✅|||
|Intelligent similar\-failure aggregation||✅||
|Azure Known Issue matching||✅||
|Comparison with historical test results||✅||
|Initial Regression identification||✅||
|Intelligent IQE review suggestions|||✅|
|Automatic Blocking ruling|||✅|
|Manual feedback and continuous improvement|||✅|
|Promotion decision support|||✅|



The first release supports querying all previous runs of the same case\. In V1\.1, the Agent selects comparable versions and analyzes whether a Regression occurred\. In the first release, IQE continues to follow the existing process to confirm Known Issues, Blocking rulings, and report figures\.



## 5\. End\-to\-End Business Process



### 5\.1 MVP Business Process





Collected results are stored in the database first, so the Dashboard can show progress\. The Agent analyzes anomalies one by one, filling in the classification and evidence for each item as it completes\. If the model is temporarily unavailable, IQE can still see which tests passed, which failed, and which are still running\.



### 5\.2 Full Business Process \(Long\-Term Plan\)



Later releases link item\-by\-item analysis with historical results and Azure work items\. After IQE review, reports can trace both the raw results and the business adjustments\.





## 6\. Feature Modules and Requirements



Each module's delivery version follows Chapter 4\. Monitoring requirements keep the numbering from the original PRD; P0, P1, and P2 indicate core, priority, and enhancement requirements within a release\.



### 6\.1 Automated Jenkins Monitoring and Job Association \(MVP\)



|Requirement ID|Feature|Requirement description|Priority|
|---|---|---|---|
|FR\-001|Multi\-Branch monitoring|Support monitoring multiple business branches at the same time|P0|
|FR\-002|Trigger discovery|Automatically discover new Triggers|P0|
|FR\-003|Downstream Job association|Retrieve all in\-scope Jobs associated with a Trigger|P0|
|FR\-004|Standalone Job monitoring|Support analyzing a specified Job Build directly|P0|
|FR\-005|Status tracking|Continuously update the actual status of running tasks|P0|
|FR\-006|Rerun detection|Identify multiple runs of the same test configuration|P0|
|FR\-007|Completeness check|Identify untriggered, missing, timed\-out, and incomplete tasks|P0|
|FR\-008|Manual rescan|Support re\-collecting a specified historical Trigger or Build|P1|



The initial release is recommended to cover the following business areas\.



|Business|Monitoring scope|
|---|---|
|Branch|dev/dkms\-7\.2, dev/dkms\-7\.3|
|Graphics|bare\-metal\-pro\-gfx|
|ROCm|bare\-metal\-rocm|
|Frameworks|bare\-metal\-rocm\-frameworks|
|Future expansion|DRM\-next, FWCI, SR\-IOV, NOI, NPI|



#### Job Discovery and Recheck Rules



|Capability|Handling|Output|
|---|---|---|
|Multi\-branch monitoring|Periodically check Triggers within the configured scope and identify the Branch from the actual build parameters|Batches for each branch on that day, business BUILD\_ID, commit, and trigger time|
|Downstream association|Match the full Trigger path and build number from Jenkins upstream records; list jobs with unclear association separately|List of Jobs and Builds for each Trigger|
|Completeness check|Compare against the test plan and scheduling records for the run, and keep tracking queued, running, timed\-out, and aborted items|Configurations executed, incomplete, and missing, with collection scope and update time|
|Rerun detection|Within a batch, identify configurations by Job path and TEST\_JOB\_ID, and distinguish runs by Build number|Latest status of each configuration, all runs, and raw links|
|Individual recheck|Accept a specified Trigger or Build link and re\-collect the corresponding results|Latest details for the specified batch or build|



A configuration is marked as missing only after the expected configuration can be verified and the scheduling window has closed\. When the plan is unavailable, coverage is shown as unknown\.



### 6\.2 Test Result Collection \(MVP\)



MonitorAgent should collect the following business information\.



|Data level|Main content|
|---|---|
|Branch|Branch name, commit, business BUILD\_ID|
|Trigger|Trigger name, number, execution time, status, link|
|Pipeline|Pipeline name, test type, test configuration ID|
|Build|Jenkins build number, execution status, duration, rerun history|
|Environment|ASIC, GPU, SUT, OS, Kernel, Driver|
|Test Plan|Test plan, suite, test scope|
|Testcase|Case name, status, duration, failure message|
|Evidence|Console log, JUnit, artifact, and error log links|



Test results must be able to distinguish the following statuses:



- Passed

- Failed

- Skipped

- Missing

- Running

- Aborted

- Not Built

- Unknown

Trigger, Build, and Testcase each record their raw status\. Test reports are collected for successful builds as well\. Items that the report explicitly states as zero display 0; when a report is unreadable, state the reason and the unknown items\. Only aggregates keep source counts, and they note which details are missing\.



Preserve Jenkins raw statuses such as SUCCESS and UNSTABLE\. A Build can be UNSTABLE and still contain both passing and failing cases\. Build status and case results are counted separately\.



### 6\.3 Rerun Detection and Result Management \(MVP\)



Track the latest status per test configuration within the same Trigger while keeping every actual run\. During a rerun the configuration shows as running, while the previous completed result is retained\.



|Action|Configuration count|Execution count|Detail changes|
|---|---|---|---|
|Collecting the same Build again|Unchanged|Unchanged|Update the status and fill in the report and evidence|
|Rerunning the same configuration in Jenkins|Unchanged|Increases by one|Both the old and new Builds are queryable; the latest run is used for current statistics|
|Rerunning the Agent on the same failure|Unchanged|Unchanged|Adds an analysis version and keeps the raw test result|



### 6\.4 Jenkins Execution Anomaly Analysis \(MVP\)



The system should identify anomalies during test execution, including:



|Anomaly type|Typical scenario|
|---|---|
|Trigger Issue|Not triggered, trigger failed|
|Scheduling Issue|Long queue time, resource lock timeout|
|Infrastructure Issue|Jenkins node failure|
|Hardware Issue|GPU, SUT, or IPKVM failure|
|Network Issue|Network connectivity or file download failure|
|Environment Issue|OS, Kernel, or environment deployment failure|
|Pipeline Issue|Pipeline script error|
|Installation Issue|Driver or test package installation failure|



For Jobs that never reach the Testcase stage, a Job\-level anomaly analysis must still be produced\.



The Agent locates the last successful step and the first anomaly from the Trigger scheduling record, the Build console, and stage logs, then quotes the raw log and suggests items to check\. For example, for a resource lock wait timeout, it should identify the resource being waited on and where the timeout occurred, and suggest checking resource occupancy and node status first\.



### 6\.5 Testcase Failure Analysis \(MVP\)



Using the JUnit results, case logs, and archived artifacts of the current run, the Agent analyzes each failure\. Each result must state the failure stage, symptoms, candidate classification, possible cause, rationale, next troubleshooting step, and the evidence that is still missing\.



|Field|Description|First delivery|
|---|---|---|
|Failure Summary|Summary of the failure symptoms|MVP|
|Failure Stage|Stage in which the failure occurred|MVP|
|Issue Category|Issue classification|MVP|
|Possible Cause|Possible cause|MVP|
|Evidence|Rationale and raw evidence|MVP|
|Known Issue|Associated existing issue|V1\.1|
|Regression Status|Result of the historical comparison|V1\.1|
|Next Action|Recommended next troubleshooting step|MVP|
|Uncertainty|Missing information and uncertainty|MVP|



Known Issue and Regression Status require existing issues and comparable historical information\. The first release does not output these two judgements; a match that was never attempted must not be labeled Unmatched\.



For example, when IQE opens `hip-test` under `bare-metal-rocm #7940`, the following is shown\.



|Item|Example|
|---|---|
|Raw Jenkins error|`hip-test failed in one or more phases (rc=1)`|
|What can be confirmed now|At least one hip\-test execution phase returned error code 1|
|Evidence still missing|The specific failing sub\-cases, the assertion content, and the corresponding logs|
|What to check first|Open the case details to locate the failing stage and sub\-case, then find the first failing assertion in the archived logs|
|Raw evidence|[View the Jenkins hip\-test case](http://10.67.69.71:8080/job/amd-staging-dkms-sustaining-dGPU/job/daily-test/job/bare-metal-rocm/7940/testReport/junit/mi100-verify/rock/hip_test/)|



This example, based on a historical error, illustrates the expected depth of analysis\. A return code alone cannot confirm a Driver problem\. When evidence is insufficient, the Agent should state what is missing and where to look further\. If the model times out or returns invalid output, the page shows the analysis as failed separately, and IQE can still view the test facts and the analysis of other cases\.



### 6\.6 Agent Failure Classification and Troubleshooting Suggestions \(MVP\)



Each analysis is linked to a specific Build or case execution\. The Agent first quotes the log to describe the observed symptoms, then gives the classification, possible cause, and next checks\. When evidence is insufficient, the item is classified as Unknown and the evidence still needed is listed\. When a model call fails, the analysis is recorded as failed and the collected test facts are retained\.



The classification scheme is based on the original RSL Triage business experience; the specific classification paths will be confirmed through internal review\.



```Plain Text
Failure
├── CI / Infrastructure
│   ├── Jenkins
│   ├── Pipeline
│   ├── Network
│   └── Environment
├── Hardware
├── Software
└── Unknown
```



### 6\.7 Basic Test Statistics \(MVP\)



|Metric|Counting rule|
|---|---|
|Test configuration|Take the status of the latest associated Build per configuration; show the distribution by Job, ASIC, and OS|
|Build execution|Count each actual execution once; keep aborted and rerun records|
|Testcase|For the current batch, count passed, failed, and skipped from the report of the latest run per configuration\. List configurations without a report separately|
|Anomaly classification|Count Job\-level anomalies and case\-level failures separately; list items under analysis, missing evidence, and failed analysis separately|



If 10 cases all time out, the MVP shows 10 failed cases, and IQE can filter by Job, platform, or classification and review the evidence for each one\. V1\.1 then uses log signatures and the run environment to determine which of them may share a single root cause, while keeping every affected case\.



### 6\.8 Intelligent Similar\-Failure Aggregation \(V1\.1\)



The system should identify similar issues based on error messages, log signatures, failure stage, test case, and run environment\.



For example, when one Driver problem causes the same failure on multiple GPUs and OSes, the Dashboard can show a single aggregated issue record\.



An aggregated result should include:



- Issue summary\.

- Affected Branches\.

- Affected Jobs and Builds\.

- Affected ASICs and OSes\.

- Number of failed Testcases\.

- Representative evidence\.

- Details of all associated failures\.

- Suggested handling direction\.

IQE can split and merge failure groups so that different issues are not merged incorrectly\.



### 6\.9 Known Issue Management and Intelligent Matching \(V1\.1\)



#### 6\.9\.1 Known Issue Data Sources



- Azure DevOps saved queries\.

- Configurable business filters\.

- Tickets added manually by IQE\.

- Historically confirmed issue records\.

#### 6\.9\.2 Management Requirements



- Support multiple queries configured for different Branches, business areas, and test scopes\.

- Support manually adding, excluding, and restoring Tickets\.

- Support updating Ticket status and related information\.

- Support saving a Known Issue snapshot for each batch analysis\.

- Support distinguishing closed, in\-progress, resolved, and obsolete issues\.

#### 6\.9\.3 Agent Matching Requirements



The Agent makes a combined judgement based on the following dimensions:



- Testcase and sub\-case\.

- Error message\.

- Call trace\.

- ASIC and OS\.

- Driver, Kernel, and Firmware versions\.

- Failure symptoms of historical Tickets\.

- Fixed\-in version and affected scope of the Ticket\.

It outputs the following match results\.



|Match result|Description|
|---|---|
|Matched|Evidence supports consistency with an existing issue|
|Possible Match|Similar characteristics exist and manual confirmation is required|
|Unmatched|No qualifying existing issue was found|
|Insufficient Evidence|Current evidence is insufficient|



### 6\.10 Regression Identification \(V1\.1\)



The system should analyze current failures against comparable historical runs\.



|Type|Meaning|
|---|---|
|New Failure|A failure observed for the first time in the current run|
|Recurring Failure|The same failure that already appeared in history|
|Suspected Regression|A comparable historical version passed and the current version fails|
|Intermittent Failure|Random passes and failures under the same conditions|
|Reappeared Issue|A fixed issue appears to have returned|
|Unknown|No valid baseline available|



The Agent should output the baseline version, the current version, historical evidence, the affected scope, and recommended verification steps\.



For a first\-time failure, whether it is a product regression must be judged together with the version, the environment, and historical runs\.



### 6\.11 Intelligent IQE Review \(V2\.0\)



**This module is the Agent capability that this project focuses on\.**



The Agent consolidates failure analysis, Known Issue matching, and Regression judgements to give IQE business handling recommendations\.



|Scenario|Agent recommendation|
|---|---|
|Confirmed and waivable Known Issue|Non\-blocking|
|Suspected new Driver Regression|Blocking|
|Hardware anomaly|Environment issue, retest recommended|
|Network anomaly|Infrastructure issue, retest recommended|
|Test script false positive|Valid test result should be corrected|
|Flaky failure|Retest and historical comparison recommended|
|Closed Bug reappearing|Suspected regression, review required|
|Insufficient evidence|Needs Review|



Manual confirmation should be retained in the early stage of intelligent review\. The conditions for automatic Blocking rulings, waiver permissions, and Promotion decision authority are pending IQE review\.



IQE engineers can:



- Accept the Agent recommendation\.

- Reject the Agent recommendation\.

- Change the issue classification\.

- Change the Blocking ruling\.

- Handle similar failures in bulk\.

- Link or remove a Known Issue\.

- Add a manual analysis note\.

- View and revert historical changes\.

### 6\.12 Test Statistics and Report Data \(by Phase\)



The system needs to support three kinds of business data\.



|Data type|Definition|
|---|---|
|Raw Results|Raw Jenkins run results|
|Reviewed Results|Valid results after IQE review|
|Report Data|Data and statistics used in the final report|



In the MVP, Team A delivers Raw Results\. IQE keeps reviewing through the existing process, retaining the raw Jenkins results and the manually confirmed statistics separately\. When review features are added later, the rationale for each adjustment is retained\.



Taking the business scenario provided by the user as an example:



|Metric|Raw data|After IQE review \(example\)|
|---|---|---|
|Failed|169|169|
|Blocking|137|17|
|Non\-blocking|32|142|
|Needs Review|0|10|



The post\-review numbers above are illustrative data\.



For a Known Issue, the business ruling may be changed to Non\-blocking while the Fail result is retained\.



For a confirmed test false positive, IQE may correct the valid Pass / Fail result\.



At the reporting layer, keep the ability to adjust statistics independently, and record the reason, the original computed value, the adjusted value, who made the change, and when\.



In the example, 17 Blocking, 142 Non\-blocking, and 10 Needs Review still add up to 169 Failed\. Business ruling changes do not affect the raw Jenkins failure count\.



## 7\. Data Storage and History Management



### 7\.1 Business Database Storage Scope \(MVP\)



**A case definition describes what was tested; an execution record describes what result a particular run produced\.** When the same case runs on multiple Builds, every result should be retained so IQE can review it\.



|Stored data|Main information|Business use|
|---|---|---|
|Batch and build|Jenkins instance, Trigger, Branch, business BUILD\_ID, Job, Build number, test configuration, and environment|Reproduce the test scope that actually ran for a given version|
|Case definition|Test project, suite, case name, parameters, and source identifier|Distinguish cases with the same name and different parameter combinations|
|Each execution|Associated Build, source execution identifier, status, time, duration, error, and raw link|Query all obtainable passed, failed, and skipped records|
|Agent analysis and evidence|Associated build or case execution, analysis status, time, model and analysis version, conclusion, log excerpt, and location information|Review the judgement made at the time and track changes after re\-analysis|
|Collection progress|Last collection time, unfinished tasks, missing details, and failure reason|Resume tracking and backfill after a service restart|



### 7\.2 Case History Queries and Recovery \(MVP\)



Queries are supported by time range, Branch, business BUILD\_ID, and case\. For example, if `rocgdb` under the same configuration passed, failed in the next version, and passed again after a rerun, the database keeps all three runs\. Re\-collecting the same Build only updates the existing record\. Re\-analyzing that failure keeps every analysis version while the execution count stays at three\.



After an interrupted collection, the system resumes tracking unfinished tasks from the saved batch and progress\. If Jenkins is temporarily unavailable, existing records remain queryable with their last update time\. If only the analysis failed, the analysis can be retried on its own\.



### 7\.3 Data Use by Phase



|Phase|New capabilities|Evidence to retain|
|---|---|---|
|MVP|Execution history queries, rerun traceability, collection recovery|Batches, builds, cases, analysis versions, evidence, and progress|
|V1\.1|Historical comparison, failure aggregation, work item matching|Comparison baselines, associated executions, grouping details, and Ticket snapshots|
|V2\.0|Manual review, feedback, and report adjustments|Original values, adjusted values, reasons, actor, and time|



## 8\. Dashboard Data Delivery Requirements



Team A owns data collection, log parsing, classification rules, and analysis quality\. Team C owns Dashboard presentation, filtering, and evidence navigation\.



### 8\.1 MVP Deliverables



|Dashboard module|Data provided by Team A|
|---|---|
|Daily Overview|Date, Branch, business version, Trigger list, and run progress|
|Trigger Overview|Expected vs\. actual configurations, downstream Job status, reruns, and coverage gaps|
|Test Matrix|ASIC, OS, test plan, Build, case status, and execution history details|
|Failure Summary|Counts and classification distribution of anomalous configurations, anomalous executions, and failed cases|
|Failure Details|Failure summary, Agent judgement, key logs, evidence links, and recommended troubleshooting steps|



Provide field descriptions and versioned samples during integration\. Both teams must confirm the pilot list, refresh cadence, scheduling end condition, version filtering, skip statistics, data transfer method, and evidence access permissions\.



### 8\.2 Future Extensions



|Dashboard module|Data provided by Team A|Proposed version|
|---|---|---|
|Failure Summary|Aggregated failure issues|V1\.1|
|Known Issues|Existing issues and their match relations|V1\.1|
|Regression|New failures and historical comparison|V1\.1|
|IQE Review|Records pending review and Agent recommendations|V2\.0|
|Review History|Manual change records|V2\.0|
|Report Summary|Statistics after review|V2\.0|



### 8\.3 Data Traceability Path



The Dashboard should support drill\-down through the following levels\.



```Plain Text
Branch
  └── BUILD_ID / Commit
       └── Trigger
            └── Pipeline
                 └── Build
                      └── Testcase
                           ├── Agent Analysis
                           ├── Known Issue
                           ├── Review Decision
                           └── Jenkins Evidence
```



In the first release, IQE can drill from Branch down to Agent Analysis and Jenkins Evidence\. Tasks aborted before testing begins open the execution log directly from the Job or Build\. Known Issue and Review Decision are added with the corresponding releases\.



## 9\. Non\-Functional Requirements



|ID|Requirement|Description|
|---|---|---|
|NFR\-01|Accuracy|Test facts are consistent with raw Jenkins data|
|NFR\-02|Completeness|Missing data and collection scope are explicitly disclosed|
|NFR\-03|Traceability|Every analysis result can be traced to raw evidence|
|NFR\-04|Explainability|The Agent provides the basis for classifications and ruling changes|
|NFR\-05|Recoverability|Independent retries are supported after collection or model failures|
|NFR\-06|Idempotency|Re\-collecting the same Build avoids double counting|
|NFR\-07|Extensibility|Support for new Branches, Jobs, and business types|
|NFR\-08|Auditability|Manual changes and historical rulings are retained|
|NFR\-09|Availability|Test facts remain available when the model is unavailable|
|NFR\-10|Data access control|Follow the authorization scope of Jenkins, Azure, and model services|



These requirements are accepted together with the related capabilities\. The first release checks collection, analysis, querying, and Dashboard data delivery; work item access checks are added after Azure integration, and change audit checks after manual review is enabled\.



## 10\. Acceptance Scenarios and Criteria



### 10\.1 Existing Real Business Samples



|Acceptance sample|What it verifies|
|---|---|
|[Trigger \#2116](http://10.67.69.71:8080/job/amd-staging-dkms-sustaining-dGPU/job/daily-test/job/trigger/2116/)|91 configurations, 93 executions, rerun detection|
|[Trigger \#2112](http://10.67.69.71:8080/job/amd-staging-dkms-sustaining-dGPU/job/daily-test/job/trigger/2112/)|Historical snapshot: 59 succeeded, 27 UNSTABLE, 5 running|
|[Job \#7940](http://10.67.69.71:8080/job/amd-staging-dkms-sustaining-dGPU/job/daily-test/job/bare-metal-rocm/7940/)|8 cases, 5 passed, 3 failed|
|Azure \#41742|Kernel failure classification and evidence|
|Azure \#41472|Build not triggered scenario|
|Azure \#41656|Environment update anomaly|
|Azure \#41249|Random test hang|
|Jarvis Run \#69|Missing, Blocking, and Known Issue statistics|



These records serve as a historical validation baseline; acceptance must be repeated after the new project is implemented\.



Historical work items can help IQE verify failure causes\. Jarvis Blocking and Known Issue statistics are reference material for later releases\.



### 10\.2 MVP Multi\-Branch and Rerun Statistics



Taking [Trigger \#2116](http://10.67.69.71:8080/job/amd-staging-dkms-sustaining-dGPU/job/daily-test/job/trigger/2116/) as an example, IQE selects `dev/dkms-7.3` and business version `11037` in the Dashboard and expands the downstream jobs\. As of the 2026\-12\-15 investigation snapshot, taking the latest run per configuration should reconcile to the table below\.



|Job|Test configurations|Actual executions|SUCCESS|UNSTABLE|ABORTED|
|---|---|---|---|---|---|
|bare\-metal\-pro\-gfx|81|81|68|13|0|
|bare\-metal\-rocm|3|4|0|2|1|
|bare\-metal\-rocm\-frameworks|7|8|3|4|0|
|**Total**|**91**|**93**|**71**|**19**|**1**|



Two configurations were each rerun once, so 91 configurations correspond to 93 executions\. Expanding `mi100-rocm-rhel810` under ROCm should show both \#7934 and \#7940, while the configuration count is counted only once\.



Opening [Build \#7940](http://10.67.69.71:8080/job/amd-staging-dkms-sustaining-dGPU/job/daily-test/job/bare-metal-rocm/7940/) should show 8 cases, 5 passed and 3 failed\. IQE can open the failure details of `rocrtst`, `rocgdb`, and `hip-test` one by one to check the raw error text, the analysis rationale, and the first troubleshooting step\.



**Reconciliation rule** · Status columns are reconciled per configuration: 71 \+ 19 \+ 1 = 91\. Execution counts are reconciled per Build: 81 \+ 4 \+ 8 = 93\. Reconciliation uses a snapshot from the same point in time; later reruns are recorded separately\.



### 10\.3 Validating Agent Accuracy



The MVP focuses on verifying whether the Agent classifies Jenkins execution anomalies and Testcase failures accurately\. Sample both anomaly types from real RSL test batches and measure them separately, so that a large number of case failures does not hide misjudgements of Job\-level anomalies\.



**Suggested validation method** · Team A retains the first analysis result and raw evidence for each anomaly\. IQE independently determines the failure category from the same set of logs, and then compares it with the Agent classification item by item\. Repeated collection or re\-analysis of the same record counts only once\.



**Failure classification accuracy = number of items where the Agent and IQE agree ÷ number of items IQE can classify unambiguously × 100%\.**



When IQE can classify an item unambiguously, an Agent result of Unknown, no output, or a failed analysis counts as a miss\. Records that IQE also cannot confirm are listed separately as pending verification, with the missing evidence noted\. If there are no confirmable records, show “Not yet assessable”\.



For example, of 20 sampled case failures, IQE can confirm 18\. If the Agent agrees on 15, misclassifies 2, and produces no output for 1, accuracy is 15 ÷ 18 ≈ 83\.3%, with the other 2 listed as pending verification\. This example only illustrates the calculation method\.



The review should also list the sampling scope, sample size, misclassification details, and evidence links\. Other quality metrics are assessed by phase as shown below\.



|Metric|Evaluation goal|Phase|
|---|---|---|
|Data collection accuracy|Verified against Jenkins|MVP|
|Downstream configuration coverage|Verified against actual scheduling and the test plan|MVP|
|Failure classification accuracy|Compared with manual review results|MVP|
|Evidence validity|IQE can navigate from the citation to the corresponding build and raw error text|MVP|
|Troubleshooting suggestion usefulness|IQE can act on the suggestion for the next check|MVP|
|Similar\-failure aggregation quality|Compared with manual grouping for wrong merges and omissions|V1\.1|
|Known Issue matching accuracy|Compared with confirmed Tickets|V1\.1|
|Regression identification accuracy|Compared with historical versions and manual conclusions|V1\.1|
|Number of incorrect waivers|Focused on genuinely blocking issues being downgraded incorrectly|V2\.0|
|Agent recommendation acceptance rate|Share of recommendations accepted by IQE|V2\.0|
|Manual review time|Compare workload before and after Agent adoption|MVP establishes the baseline, then continuous comparison|



The sample size, classification granularity, and accuracy acceptance thresholds are pending review and confirmation by IQE and Team A\.

> （注：部分内容由豆包工作 AI 生成）

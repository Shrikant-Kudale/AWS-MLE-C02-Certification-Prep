# Day 12 - Agents: Bedrock Agents Classic and Amazon Bedrock AgentCore

**Curriculum date:** 2026-10-12 (schedule label)
**Exam:** MLA-C02 | **Domain 2:** ML Model and Foundation Model (FM) Development | **Task 2.1:** Choose a modeling approach

## Availability change (read first)

Per the Bedrock user guide:

- Amazon Bedrock Agents is now **Amazon Bedrock Agents Classic**, in maintenance mode and **closed to new customers since July 30, 2026**. No new features are planned and no end-of-life date was given.
- Accounts without prior usage in the preceding 12 months receive `AccessDeniedException` on `CreateAgent` and `InvokeInlineAgent`. Eligibility is per account. Eligible accounts keep working, with the model catalog frozen.
- The `bedrock-agent` API namespace and IAM prefixes are unchanged.
- AWS directs new work to **Amazon Bedrock AgentCore**.

The exam may use either name. Know Classic concepts (action groups, traces, memory, collaboration) and their AgentCore equivalents.

## Architecture guide

```mermaid
flowchart LR
  U[User] --> APP[Application]
  APP --> C[Agents Classic: InvokeAgent]
  APP --> R[AgentCore Runtime or harness]
  C --> AG[Action group: OpenAPI or function schema] --> L[Lambda tool]
  R --> GW[AgentCore Gateway: MCP tools] --> L
  R --> M[AgentCore Memory]
  R --> I[AgentCore Identity]
  C --> KB[(Knowledge base)]
  R --> KB
  C --> T[Traces]
  R --> O[AgentCore Observability / CloudWatch]
```

An agent loop: reason about the request, pick a tool, supply arguments, observe the result, repeat, then answer.

## AgentCore building blocks

| Service | Role |
|---|---|
| Runtime | Serverless, session-isolated hosting for agent code in any framework |
| Harness | Managed agent defined by configuration (model, tools, instructions) |
| Gateway | Turns APIs and Lambda functions into MCP tools |
| Memory | Short-term events and long-term extracted records |
| Identity | Inbound authentication and outbound credentials for tools |
| Code Interpreter, Browser | Managed sandboxed tools |
| Observability, Evaluations | Traces, metrics and agent quality scoring |
| Policy | Rules governing which tool calls are allowed (check regional availability) |

## Capability mapping

| Agents Classic | AgentCore |
|---|---|
| Action group (OpenAPI/Lambda) | Gateway target exposed as MCP tool |
| Return of control / `AMAZON.UserInput` | Inline function tool; client executes and returns the result |
| `AMAZON.CodeInterpreter` | Code Interpreter |
| Session and `SESSION_SUMMARY` memory | AgentCore Memory strategies |
| Supervisor and routing collaboration | Agent-as-tool or framework orchestration; routing mode has no direct harness equivalent |
| Stage prompt overrides | Not directly replicated in the harness |

## Choosing an approach

| Need | Choose |
|---|---|
| Fixed, auditable sequence of steps | Step Functions (or Bedrock Flows), not an autonomous agent |
| Single grounded Q&A | Knowledge base `RetrieveAndGenerate` |
| New managed agent with little code | AgentCore harness |
| Custom framework and orchestration | AgentCore Runtime |
| Maintain an existing eligible agent | Agents Classic, with a migration plan |

## Core Classic concepts

**Action groups.** An OpenAPI schema or function details describe operations; descriptions guide tool choice. A Lambda receives `actionGroup`, `apiPath`, `httpMethod`, `parameters`, `requestBody` and session attributes, and must return the matching `messageVersion`/`response` envelope. The Lambda resource policy must allow `bedrock.amazonaws.com`, scoped with source account and agent ARN. After edits, call `PrepareAgent`; aliases point to versions.

**Traces.** `InvokeAgent` with `enableTrace=True` streams `preProcessingTrace`, `orchestrationTrace` (rationale, invocation input, observation), `postProcessingTrace`, `guardrailTrace` and `failureTrace`. Collaboration adds routing and collaborator detail.

**Memory.** `sessionId` keeps conversation context until the idle timeout. `sessionAttributes` pass values to tools; `promptSessionAttributes` reach the prompt. Cross-session memory uses `memoryId` with summarization, produced when a session ends.

**Multi-agent collaboration.** A `SUPERVISOR` plans and delegates to collaborators; `SUPERVISOR_ROUTER` routes simple requests directly. More agents add latency, tokens and debugging effort, so split only for distinct domains or permissions.

## Safety

Treat model-chosen arguments as untrusted input. Validate in the tool, enforce authorization from trusted identity (not from the prompt), use least-privilege roles, require confirmation or return of control for irreversible actions, make writes idempotent, and apply Guardrails against prompt injection.

## Exam traps

1. An agent is the wrong answer when the workflow is deterministic.
2. Vague tool descriptions cause wrong tool selection; fix the schema before changing models.
3. Edits to a Classic agent are not live until prepared and the alias updated.
4. Session memory is not long-term memory.
5. Traces explain tool decisions; CloudWatch metrics alone do not.

## Enterprise use case

A retailer's support agent looks up orders and opens return requests. The Gateway exposes a Lambda tool, Identity carries the customer's token, Memory remembers preferences per actor, refunds above a threshold pause for human approval, and Observability traces every tool call.

## Lab

Files: `order_api.openapi.json`, `order_tool_lambda.py`, `agent_client.py`.

1. Deploy `order_tool_lambda.py` (Python 3.12, handler `order_tool_lambda.handler`). It uses in-memory sample orders, so it is safe to test.
2. Eligible Classic accounts: add an action group with the OpenAPI file, prepare the agent, then run `python agent_client.py classic --region <r> --agent-id <id> --alias-id <alias> --prompt "Where is order ORD-1001?"`.
3. AgentCore users: register the Lambda as a Gateway target with tool names `getOrder` and `createReturn` and inputs matching the schema.
4. Invoke a deployed runtime: `python agent_client.py runtime --region <r> --runtime-arn <arn> --prompt "..."` (your agent must accept a JSON `prompt` field).
5. Test memory: `python agent_client.py remember ...` then `recall`.

## Cost and cleanup

Model tokens, Lambda, memory and AgentCore compute are billable. Delete the Lambda, gateway targets, gateway, memory, runtime, any Classic agent aliases and agents, and log groups. Call `agent_client.py stop-session` to end a runtime session early.

## Scenario questions

### Q1
A new AWS account created in October 2026 receives `AccessDeniedException` when calling `CreateAgent`, although IAM permits it. What should the team do?

- A. Add `AdministratorAccess`
- B. Retry in a loop
- C. Build on Amazon Bedrock AgentCore
- D. Delete and recreate the IAM role

<details><summary>Answer</summary>

**Correct: C.** Agents Classic is closed to accounts without prior usage; AgentCore is the supported path.
- A is wrong: the block is service availability, not permissions.
- B is wrong: the error is not transient.
- D is wrong: a new role does not change account eligibility.
</details>

### Q2
An agent repeatedly calls the refund-status operation when users ask to start a return. What is the best first fix?

- A. Clarify the operation summaries, descriptions and parameter descriptions, then verify in traces
- B. Increase the Lambda memory
- C. Turn off traces
- D. Increase the idle session timeout

<details><summary>Answer</summary>

**Correct: A.** Tool selection relies on schema text, and traces confirm the reasoning.
- B is wrong: compute size does not influence tool choice.
- C is wrong: it removes diagnostic evidence.
- D is wrong: session length does not disambiguate tools.
</details>

### Q3 (Select TWO)
A banking agent can transfer funds. Which controls most reduce risk from prompt injection?

- A. Tell the model to be careful
- B. Authorize each transfer in the tool using the authenticated user's identity
- C. Give the tool role full account access to avoid failures
- D. Require explicit user confirmation outside the model for transfers
- E. Store the user's password in session attributes

<details><summary>Answer</summary>

**Correct: B and D.** Deterministic authorization and out-of-band confirmation hold even if the model is manipulated.
- A is wrong: instructions can be overridden.
- C is wrong: it widens the damage.
- E is wrong: it exposes credentials.
</details>

### Q4
A team has a LangGraph agent and wants managed, session-isolated hosting without rewriting it. Which service fits?

- A. Bedrock Agents Classic action groups
- B. A Bedrock knowledge base
- C. SageMaker batch transform
- D. AgentCore Runtime

<details><summary>Answer</summary>

**Correct: D.** Runtime hosts framework-agnostic agent code with isolated sessions.
- A is wrong: it would require rebuilding in Classic, which is also restricted.
- B is wrong: it provides retrieval, not hosting.
- C is wrong: it is offline inference.
</details>

### Q5
An agent must recall a returning customer's preferences in conversations weeks apart. What is required?

- A. Reuse one session ID forever for all customers
- B. Long-term memory keyed to the customer (AgentCore Memory strategy, or Classic memory with a stable `memoryId`)
- C. A higher `temperature`
- D. Only `promptSessionAttributes` from the first call

<details><summary>Answer</summary>

**Correct: B.** Long-term memory persists extracted information across sessions, scoped per user.
- A is wrong: it mixes users and sessions expire.
- C is wrong: sampling does not store state.
- D is wrong: attributes do not persist automatically across sessions.
</details>

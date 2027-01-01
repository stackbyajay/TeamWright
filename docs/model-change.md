# Change the model behind an employee

TeamWright 0.5.2 · [Workforce](workforce.md) · [Knowledge](knowledge.md) · [Onboarding](onboarding.md)

## Responsibility by layer

| Layer | What it does | Where it lives |
|---|---|---|
| Employee | Owns an assignment, role, history and current model configuration | Local workforce database and a named profile |
| Model | Generates an answer to one public request | Local Ollama, OpenAI Chat Completions, Anthropic Messages, an explicitly selected compatible endpoint or a trusted custom adapter |
| Lead and programme manager | Scope, propose roles, record agreement, check dependencies and report blockers | Python policies and the queue. A model may propose a plan. Policy decides whether it is admissible. |
| Verifier | Checks task criteria against a submitted artefact independently of model confidence | Trusted checks and evidence, with restricted execution for the coding sample |
| Reviewer | Challenges the assumptions behind the checks, evidence or implementation | A person or independent agent operating under the review plan |

Python implements coordination and the main engineering queue currently accepts flat Python modules. The C17 checker is separate. The benchmark can measure explanations and designs too. Changing language models does not add a kernel builder, new language compiler, operating-system permissions or access to third-party services.

## Configuration

Use one configuration file per deployment, outside the source repository. Name a profile after the employee. Alternative definitions for the **same** employee belong in different files. These examples require suitable installed or authorised model IDs. No example includes a key.

Local file, for example local.toml

```toml
[profiles.eva]
kind = "ollama"
model = "qwen2.5-coder:3b"
endpoint = "http://127.0.0.1:11434/api/chat"
max_tokens = 256
timeout = 300
```

Alternative OpenAI file

```toml
[profiles.eva]
kind = "openai"
model = "choose-your-exact-chat-model"
key_env = "OPENAI_API_KEY"
max_tokens = 256
timeout = 120
```

Alternative Claude file

```toml
[profiles.eva]
kind = "anthropic"
model = "choose-your-exact-messages-model"
key_env = "ANTHROPIC_API_KEY"
max_tokens = 256
timeout = 120
```

Proposed Gemini compatibility file for an explicitly approved VPS pilot

```toml
[profiles.eva]
kind = "openai"
model = "choose-your-exact-gemini-model"
endpoint = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
key_env = "GEMINI_API_KEY"
token_field = "max_tokens"
max_tokens = 256
timeout = 120
```

The kind identifies the protocol. The endpoint determines where a request goes. [Google's compatibility documentation](https://ai.google.dev/gemini-api/docs/openai) describes the endpoint. Live Gemini compatibility has not been verified. Replace placeholders with the exact authorised model name before running doctor. Routed work and onboarding check the reported identity. A provider that returns a different alias can fail this check. Use an immutable model version where supported. A changed deployment behind an unchanged identifier may need a fresh explicit binding.

Do not give credentials to the worker or include them in a prompt. A hosted provider receives the public work request, including selected project facts and any sources and public tests in that request. Only enable it for material approved for that destination. A custom adapter is trusted executable code. It needs independent review.

## Transition sequence

1. Resolve active work before the change. Save a workforce backup, source, closed evidence and the old binding ID. Publish the outgoing engineer's handoff using the current project, employee and epoch. Include the verified rule, an example, known limitations and the next verification step. Obtain a separate review. See the [handoff example](knowledge.md).
2. Select a replacement configuration with the **same employee label**. Confirm the model, risk and any spend before invoking it. The following commands are offline. Replace the two IDs and the trial skill with the reviewed values.

```sh
python3 -B -m aura doctor --config replacement.toml --profile eva
python3 -B -m aura workforce history company.sqlite audio
python3 -B -m aura workforce switch company.sqlite audio eva --previous BINDING_ID \
  --handoff-id HANDOFF_ID --config replacement.toml --trial-skill pcm
python3 -B -m aura onboard status company.sqlite audio eva
```

3. The switch requires a changed configuration, a current active binding and a matching public, independently reviewed handoff. It links the replacement to that record and the current public revision. The role survives. The former onboarding result and skill credits do not. The general enrol command remains available for new employees and administrative changes. Use switch when a reviewed continuity record is required.
4. Install a new reviewed exam for the current public brief. Include a factual question and a [worked application with fresh inputs](practical-qualification.md). Both are mandatory after a change. Store expected answers in the trusted local exam file and database. Use the [onboarding commands](onboarding.md). Exam registration is offline. Checking a model sends a real request.
5. Keep the replacement in a permitted trial until its work has independent evidence. Qualify only a reviewed and successfully replayed export. Pass the current binding into each new assignment. Never reuse approval of a different staffing plan.

## What we tested

The same project specialist moved through simulated Ollama, OpenAI and Anthropic responses. The test used the actual provider serialisers, request shapes, admission flow and receipt checks. It exercised three profile generations. Only the original generation held the initial engineering receipts. Both replacements required new knowledge checks.

A live Ollama transfer separately used two distinct model digests. The original worker published a calibration rule. Its replacement recalled the rule but made an arithmetic error applying it. For deterministic transformations, have the engineer produce a testable function and let an independent executable check compute the expected result. Do not infer engineering competence from factual recall.

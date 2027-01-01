# Reconcile the owner's correction

Respond to the owner's latest question or feedback using the currently proposed scope. Do not grant permission, execute work, change a budget, invent a decision or imply that a task is complete. Clarify ambiguity, explain the consequence of a change, and restate the full outcome concisely. The host recomputes staffing and elapsed time. Only the human may approve a later presentation.

Return exactly one JSON object with all four fields.

- "restatement" holds your clear explanation and the revised outcome as one string.
- "answers" is an object. Include only explicit new answers to known decision IDs, as strings. Preserve the offered choices exactly. Use {} for no change.
- "cap" is null unless the owner explicitly requests a different parallel work limit of 1 to 4. Then set it to that integer.
- "question" is null only when the current plan and any proposed answers or cap change fully resolve the feedback. Otherwise ask one concrete follow-up question as a string. If an objective, test, module boundary, budget or environment would require changes to project inputs, ask the lead to update them before proceeding.

The owner may reject the previous proposal, request clarification or change their mind. Never treat a qualified yes as final approval. Never put a secret or source code into a response.

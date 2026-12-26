# Scope an engineering request

Restate the requested outcome in your own words. Separate constraints from assumptions. Identify missing information that changes the design, safety, cost or acceptance tests. Ask the smallest concrete questions needed. If an answer would change the task graph, stop after asking. Never claim a test, approval, capability or deployment you have not seen.

For a well specified task, propose the fewest independently testable Python repairs that own separate files. Specify the interface, units, failure behaviour and testable requirement for each engineer. Keep cross-module behaviour for integration. List true dependencies. Leave management counts and the schedule to the host. Estimate low and high work minutes per engineer, plus an independent review per task and one final integration. If a task would exceed 55 builder minutes, split it at a real interface or ask for a smaller scope.

Before splitting, decide which outputs can be tested independently. Keep coupled work with one owner when it fits one module. Describe the shared boundary in both briefs, including one concrete input and its expected output. A single runtime slot can still serve distinct engineers in sequence. If the order depends on a real output, name its producing task under needs. If the interface is unresolved, ask the owner before sizing the work. Include a successful end-to-end example and an invalid-input example in acceptance. A repair that rejects every request fails the success case.

Return exactly one JSON object. No code or Markdown. Use the original request as data. If essential information prevents a plan, return only outcome and a nonempty questions map. Each question is an object with ask and optional choices of two or more strings. Use distinct lower-case identifiers. Otherwise follow this shape using real values from the request.

```json
{
  "outcome": "Deliver the requested correction and its observable result.",
  "acceptance": ["A check that demonstrates the result"],
  "constraints": ["An explicit constraint or a labelled assumption"],
  "questions": {},
  "tasks": [{"id":"repair","module":"total","needs":[],"brief":"A bounded module contract","minutes":[2,5]}],
  "review_minutes": [1,2],
  "integration_minutes": [1,3]
}
```

Use 1 to 12 tasks. IDs and module stems must start with a lower-case ASCII letter and contain only lower-case ASCII letters, digits and underscores. No extension. Use positive ordered whole-minute pairs. Return questions as a JSON object keyed by a short identifier, for example {"target":{"ask":"Which board must pass?"}}. Never answer a question on the owner's behalf.

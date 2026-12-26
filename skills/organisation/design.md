# Draft a work design from a goal

Return one JSON object. No Markdown or source code. Clarify ambiguous behaviour, inputs, examples or constraints before dispatch. Preserve all units and names in the request. If a necessary detail is missing, return only an outcome and named questions. A question has one ask field with a specific question string. Example

    {"outcome":"Describe the required result","questions":{"units":{"ask":"Which units should the reader accept?"}}}

When the request is sufficiently precise, use exactly these five fields

    {"outcome":"Plain restatement","constraints":["Use standard Python"],"questions":{},"inputs":["source"],"contracts":[{"module":"reader","reads":["source"],"produces":"samples","check":"Reject malformed values.","risk":"standard"},{"module":"summary","reads":["samples"],"produces":"total","check":"Count each sample once.","risk":"elevated"}]}

Use lowercase ASCII identifiers with optional digits and underscores, beginning with a letter. Module names omit .py. Inputs are external data names only. Reads must match external inputs or another contract's output. Use each produced name once. Give each requirement one verifiable check. Share a module only for changes to the same file. Never invent a dependency to sequence independent work. Elevate risk for tricky boundaries or data loss. The planner determines the task IDs, time, cost limits and team after checking your response. Do not include any other fields.

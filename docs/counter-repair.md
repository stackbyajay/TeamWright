# Reading a counter assignment

Run the example on a trusted local host from the project root.

```sh
home=$(mktemp -d)
python3 -B -m tools.requirement_repair examples/counter20/roll.json "$home/session"
```

The machine counts pulses and reports a mark on a roll. At 40 pulses the mark returns to its first position. The machine must still remember all 40 pulses. Change “store the cumulative pulse count” to “keep the pulse count within the current roll” in a copy of the example and run in a fresh directory. The same display examples now require a different edit.

The command accepts three small Python integer functions, the English brief and public examples of final output. It looks for explicit units, group sizes and what the first two stages must remember. It tries one change at a time in memory, checks group boundaries, and submits at most one candidate. A tie within one function needs an arithmetic proof. An unsupported description, a conflict or an unresolved tie leaves the original files in place. If examples already pass but a boundary check fails, the result is SILENT_VIOLATION and no repair is submitted.

Reuse the directory only for the identical assignment. An interrupted submission consumes its attempt. AWAITING_REVIEW means the proposal needs separate tests. Call `aura.requirement_repair.review(home, original_project, tests=tests, inventory=inventory, reviewer=reviewer)` with the same session directory, the original input dictionary and a separately prepared unittest suite. The suite must detect the original fault and pass twice on the proposal. A veto retains the original. Human approval remains separate.

The reader recognises a small vocabulary and a limited grammar. It can miss or misread a requirement. A proof only compares the proposed expressions. It does not certify the interpretation of the brief. Use trusted exercises only. This command issues no model requests and does not change the live qualification path.

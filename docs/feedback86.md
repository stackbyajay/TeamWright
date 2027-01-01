# TeamWright 0.8.6 · Reopening the known encoder task

The previous implementation was returned unchanged in four responses over two trials. This experiment gives the same local worker one attempt to implement the function from its contract, verified helper definitions and public trace. It strips the original source listing and the rejected answer from the exact v0.8.5 trace request. The older helper examples are also absent. All other message text, model settings and output schema remain fixed.

The local launcher checks the original verified handoff and the saved failed control. The SQLite worker still retains the failed project internally for validation. Only the serialized request reaches the model. One call consumes the entire slot, including a failed request. No generated answer may execute before inspection. Independent file checks and a successful queue join are both required for export.

A successful correction demonstrates recovery on this known case. The earlier trace is a historical comparison. One run cannot identify which removed example affected the response, establish a general coaching effect or show transfer to an unseen project.

Run the offline checks from the repository root with `python3 -B -m unittest tests.test_feedback85 tests.test_feedback86`. The private evaluation and replay files accompany the owner archive.

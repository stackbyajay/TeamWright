# Test an assumption before editing

Choose one public behavior promised by the brief. Look for the smallest input where two plausible implementations disagree. Derive the expected result independently of the draft. In calculations, keep the input exact until the required conversion. Compare the operation on the original operands with doing an intermediate conversion first. Try a halfway point and both neighbors at different scales. For sequences or state changes, try the last item before a boundary, the boundary and the first item beyond it.

Write a small executable test for that behavior and a passing neighbor. Use the documented input types. Keep speculative extensions, undocumented exceptions and private implementation details outside the test. Report an ambiguous requirement separately. A passing test is useful evidence too.

Submit the test before the fix. Keep the draft unchanged if you cannot reproduce a problem. Otherwise repair the cause, preserve the check, and let an independent operator rerun it against the reference and both submissions. Record disagreements even when the candidate looks better than the reference.

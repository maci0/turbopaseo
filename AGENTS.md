# Repository editing rules

Before completing a task, evaluate every documentation or comment addition or
modification, including to this file, against these rules. Review only affected
content and relevant dependencies, not the whole repository.

- Remove redundancy, filler, unnecessary qualifiers, and verbose phrasing. Prefer
  compact, unambiguous wording and targeted edits.
- Combine overlapping statements only when their meaning, scope, and precedence match.
- Preserve technical meaning, intent, constraints, invariants, requirements,
  prohibitions, exceptions, conditions, meaningful qualifiers, ordering, dependencies,
  normative terms (MUST, SHOULD, MAY), verification steps, paths, commands,
  references, statuses, and decisions.
- When editing prose, keep functional code, machine-readable directives, annotations,
  and tooling-sensitive comments unchanged.
- Put accuracy, completeness, and clarity before brevity. Leave text unchanged when
  equivalence is uncertain or the gain is negligible.
- Verify the diff for omissions, assumptions, weakened requirements, or behavior changes.

---
name: delete-comment
description: Prune code comments from a target scope by classifying every comment and acting on each class. Keep restatements that save reading (Block Summaries), move decisions to the ADR, and delete tautologies, stale comments, and excuses. Variant of Matt Pocock's comment-deletion prompt. Invoke as /skill:delete-comment.
disable-model-invocation: true
---

# Delete comments

Remove code comments from a target scope by classifying every comment, then acting on each class. Keep the comments that save reading and the knowledge behind decisions; delete only what costs attention. Assume a **ratchet**: this run may not reach zero, but the count must go down and never back up.

Classification has two tiers. First decide whether the comment is worth keeping as a Block Summary. If not, classify it among the deletable classes and delete it.

## Target scope

The scope is the codebase, or one section of it, named by the caller. If the caller names no scope, ask which one. Sweep that scope only.

## Tier 1: keep or deletable

The only kept class is the **Block Summary**. A Block Summary is one short comment above a non-trivial block that states the block's *effect* so the reader can skip reading the block. It says what the block does, not how.

- The comment must let the reader skip the block, not force them to read it anyway.
- The block must be non-trivial. A comment over a single line or two is a Tautology, not a Block Summary.
- The comment states *what*, never *how*.

The tie-breaker is strict: if a comment is classified as deletable, delete it. Do not rescue it by re-labelling it as a Block Summary; instead narrow the deletable definition so useful comments never land in a deletable class.

## Tier 2: the deletable classes

Classify the rest into exactly one of these four. Class decides the action.

| Class | Definition | Action |
|---|---|---|
| Tautology | Restates the code without saving the reader from reading the block. | Delete. |
| Stale | References behaviour or code that no longer exists. | Delete. |
| Excuse | Admits the implementation is a hack or a shortcut. | Delete, and file an issue describing the hack. An excuse is a permission slip: removing it without capturing the debt raises the chance the shortcut is mistaken for design. |
| Decision Record | Documents a non-obvious choice, a reason, a constraint, or a trade-off. | Move to the ADR before deleting the comment. |

Classify with the positive bar in mind: a comment that records *why*, a surprising constraint, or an explored-and-rejected alternative is a Decision Record. A comment that merely narrates *what* the code does is a Tautology.

## Steps

1. **Scope.** Confirm the target scope with the caller, or ask. Report the scope before touching any file.
2. **Audit.** Read every comment in scope. Produce a table: file, comment, class. Every comment must appear exactly once. No comment may be unaccounted for. Flag the kept Block Summaries in a separate column.
3. **Act on Excuse.** For each Excuse comment, file an issue that names the file and the hack. Attribute the issue so the debt is tracked. Do this before deleting the admission.
4. **Move Decision Records.** For each Decision Record, capture the decision in the ADR. Preserve the non-obvious detail from the comment. Then delete the comment. If the decision is already an ADR, deleting the comment is safe.
5. **Delete.** Delete every Tautology, Stale, and Excuse comment, and every Decision Record comment already moved to the ADR. Keep the Block Summaries. Do not delete or edit the surrounding code.
6. **Ratchet.** Record the before and after comment count for the scope. The count must not increase. Erring toward keeping a borderline comment is correct. The count falls; it never rises.
7. **Report.** Report the per-class tally and the lines of code shed by deleting comments. Under a "refactor candidates" heading, list each kept Block Summary's block as a refactor candidate. Flag only; do not refactor.

## Completion criteria

The run is done when every step finishes with its condition true:

- Every comment in scope has a class and appears in the audit table.
- An issue exists for every Excuse comment.
- Every Decision Record is captured in the ADR (or already existed there).
- The deletable classes are deleted, and Block Summaries are kept, with no code edited.
- The recorded count for the scope has not increased.
- The report lists the per-class tally, the line estimate, and the refactor-candidate blocks.

A comment left in place outside the ratchet step must be reported to the caller with its reason.
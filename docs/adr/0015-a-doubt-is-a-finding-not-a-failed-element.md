# A doubt is a finding, not a failed element

A check can doubt a part that was read, as a table that may have lost a column in reading. `result.v1` 1.1.0 holds such a doubt in an optional list, `findings`, beside the elements, and names in a second one, `checks`, the checks that ran. Agreed by the owner on 2026-12-28.

**Not a failed element.** `failed` means *not read*, everywhere: the job ends as `partial`, the command exits with 3, and the app says that the part could not be read. A table that is only suspect was read, and a check that is now and then wrong would make a good document partial. So a finding changes no element, no status and no exit code; and a part that was not read stays a failed element, and is not said again as a finding.

**`checks` beside `findings`.** No finding says nothing by itself: a check that found nothing, one that never ran and a result from before there were findings would look alike. `checks` names what ran, each `done`, or `could_not_run` with why. A result with neither list means *not known*.

**Strict readers of 1.0.0.** That schema takes no member it does not name and no other version, so a reader that validates against its own copy of it refuses every 1.1.0 result, whether it has findings or not. A reader that follows the contract's rule for consumers, to ignore what it does not know, reads it as before. A 1.0.0 result stays valid under the new schema.

## Considered options

- **A failed element for the doubt.** No change of the contract, and every consumer would show it at once. It says *not read* of what was read.
- **A member on the element.** A finding can be about a page, about one table of an element that holds several, or about rows and columns, and an element can have more than one.
- **A file beside the result.** Nothing changes for a reader of results, but the app, `avikala check` and a later second reading would each have to keep two files together, and the job API would need a second operation.

## Consequences

- `kind` is a closed list, so a new one is a new major version. The names of checks and of their rules are open: a consumer that does not know one shows the finding's `reason`.
- `reason` is words for people and may be reworded, so nothing is told apart by it.

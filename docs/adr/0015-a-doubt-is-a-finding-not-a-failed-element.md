# A doubt is a finding, not a failed element

A check can doubt a part that was read, as a table that may have lost a column in reading. `result.v1` 1.1.0 holds such a doubt in an optional list, `findings`, beside the elements, and names in a second one, `checks`, the checks that ran. Agreed by the owner on 2026-12-28.

**Not a failed element.** `failed` means *not read*, everywhere: the job ends as `partial`, the command exits with 3, and the app says that the part could not be read. A table that is only suspect was read, and a check that is now and then wrong would make a good document partial. So a finding changes no element, no status and no exit code of a parse; and a part that was not read stays a failed element, and is no finding, so there is no kind for it: a second place could only disagree with the first.

**`checks` beside `findings`.** No finding says nothing by itself: a check that found nothing, one that never ran and a result from before there were findings would look alike. `checks` names what ran, each `done`, `incomplete` with why, or `could_not_run` with why. A check that looked at part of a document is neither of the other two: under `could_not_run` a doubt it did make would stand beside the claim that it never looked. A result with neither list means *not known*.

**Strict readers of 1.0.0.** That schema takes no member it does not name and no other version, so a reader that validates against its own copy of it refuses every 1.1.0 result, whether it has findings or not. A reader that follows the contract's rule for consumers, to ignore what it does not know, reads it as before. A 1.0.0 result stays valid under the new schema.

## Considered options

- **A failed element for the doubt.** No change of the contract, and every consumer would show it at once. It says *not read* of what was read.
- **A member on the element.** A finding can be about the whole document, about a page, about one table of an element that holds several, or about rows and columns, and an element can have more than one.
- **A file beside the result.** Nothing changes for a reader of results, but the app, `avikala check` and a later second reading would each have to keep two files together, and the job API would need a second operation.

## Consequences

- The kinds of finding are an open list, as element types are: a consumer reads one it does not know as `doubtful`, so a new one is a minor version. The names of checks and of their rules are open too, and a consumer shows the finding's `reason`. The states of a check are closed.
- The lists and their texts are bounded in the schema, since a bound added later would be a new major version.
- `reason` is words for people and may be reworded, so nothing is told apart by it.

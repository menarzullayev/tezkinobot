# 0007 rollout: deploy notes (tezkinobot)

State at origin/main f56f338 (PR #114 merged; #107 is 13cbd4614). Nothing from this rollout is deployed yet: the live bot runs the
code from before 4b4e12b (PR #102).

## Minimum SHA
- For the file manager ownership fix: **13cbd4614** (#107). Until it is deployed, a user who knows another user's file or
  folder id can act on it through the bot (rename, move, delete, share). Deploy this SHA first.
- Other merged PRs of the rollout: 4b4e12b (#102) and everything after it through 13cbd4614.

## Merged in this rollout (after #102)
| PR | Merge commit | Change |
|---|---|---|
| #101 | cb7b027 | files API queries into the storage module |
| #103 | a1c964f | file manager characterization tests |
| #104 | c5919b7 | bot file manager moved into the storage module |
| #105 | 7e0aebf | streaming, login and promo queries into module infrastructure |
| #106 | 5841d26 | gate slot health queries into the access module |
| #107 | 13cbd46 | file manager checks the owner of every file and folder |
| #108 | 0bea0a4 | admin metrics queries into the owning modules |
| #109 | 3efe41d | Stars ledger read into the access module |
| #110 | a5bd90e86 | admin slot queries into the access gate infrastructure |
| #111 | 00e7ec1 | funnel login and account lookups into identity accounts |
| #112 | 8e81eae | headline counts into the owning modules |
| #113 | b5e1b0e | complaint and public-title queries into their modules |
| #114 | f56f3388a | fleet backlog count and panel DB probe out of presentation |

## What must change on the server
- Nothing that is not in the code. Between 4b4e12b and origin/main (checked at the time of writing with
  `git diff --name-only 4b4e12b origin/main`: 37 files) no migration, no environment variable and no compose or deploy
  file changed.
- Restart the bot process after the deploy; the query moves are behaviour-neutral, the ownership fix is not.

## Not deployed
- Everything above. No deploy has been run from this rollout, and this document does not authorise one.
- Operations work for 0007 (ops port, Healthchecks heartbeat, Sentry scrubber, Fluent texts) is not merged. Its notes
  will be added when it lands.

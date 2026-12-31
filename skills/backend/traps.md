# Traps in backend work

Each row cost somebody hours. Read the group you are working in. How shells, logs, CI and probes mislead is in the traps of the `platform` skill, when it is installed.

## ORMs and zero values

| How it shows | Why | What to do |
|---|---|---|
| You save `false`, the row and even the response say `true`. | A model default of `true` replaces the zero value at insert. Some ORMs also write it back into your object. Naming the columns explicitly may not help. | Give booleans no default of true in the model. Use a nullable type where "not set" has a meaning. |
| A lookup failed, yet the code goes on with an object whose id is all zeros. | The repository returns a pointer to an empty struct together with the error. | Branch on the error. Never decide from "is the pointer nil". |
| `if client == nil` lets a nil client through and the process crashes. | In Go, a typed nil pointer inside an interface is not equal to nil. Some assertion libraries say it is, so the test disagrees too. | Pass a literal nil, or check once in a shared helper. |
| A stored secret reads back empty, without an error. | The ORM derived a column name from an odd field name (GORM makes `o_id_c_key` of `OIDCKey`), the migration created another. Both columns exist. | Write the column name out for every field with an abbreviation in it. Compare the model with the live table. |
| Raw SQL shows two default rows, the API shows one. | The ORM hides soft-deleted rows, SQL does not. | Add `deleted_at IS NULL` to each manual query before you report a defect. |
| An insert is refused by a check constraint for rows that never set the field. | The constraint allows null, the language writes an empty string. | Allow the empty string, or make the field nullable. Decide it when you write the constraint. |

## JSON and patches

| How it shows | Why | What to do |
|---|---|---|
| The service answers 200, the one in front of it 500. | A rare branch returns an array where the others return an object, and the typed client cannot decode it. | Read the whole handler, not only the diff. Decode every branch into the type of the client. |
| `{"field": null}` changes nothing. | The decoder turns null into a nil pointer, which looks like an absent key. | Keep the raw value for fields that can be cleared, and test absent, null and value. |
| A removed key is still there after a merge patch that no longer lists it. | In a JSON merge patch, absent means "no opinion". Only null deletes. | Send null for each removed key. Check that a patch with removals only is not skipped as empty. |
| A flag is missing and nobody knows if it is false or unsupported. | "Omit when empty" drops false. | Send it always, or pin with a test what absence means in this version. |
| A redaction reports success and the secret is in the output. | A parent on the path was a string, the walker returned "not found" with an error, and the loop skipped both cases alike. | Treat a type clash as failure and remove the parent. Take the "redacted" flag from what the function did. |

## SQL and migrations

| How it shows | Why | What to do |
|---|---|---|
| A filter on `status <> 'deleted'` loses rows. | Null compared with anything is null, so rows without a status drop out. | `IS DISTINCT FROM`, or an explicit `OR status IS NULL`. |
| The fix in an old migration works on new installations only. | The runner tracks the file name and compares no checksum, even when it has a column for one. | A new file. The same goes for generated seed files with a fixed name. |
| A constraint is still the old one, and there is no error. | A procedural block caught its own exception, or a second replica ran it at the same time. | Plain statements, one per call, errors returned. Read the constraint back from the catalog. |
| An index is missing on fresh databases only. | An old migration names a table that no longer exists. A lenient runner skipped the whole file, with unrelated statements in it. | Treat "skipped" in a migration log as a failure. Clean the dead statements out of the old file, the one case for touching it. |
| Nobody can say if a table was emptied or never filled. | Statistics counters are reset by a crash or by hand, and a vacuum can cut an emptied table back to nothing. | In Postgres, look at the size of the primary key index: deletes and a plain vacuum do not shrink it, so more than one page means there were rows, or inserts that were rolled back. First check that nothing rebuilt it (`TRUNCATE`, `VACUUM FULL`, `REINDEX`). |

## Time

| How it shows | Why | What to do |
|---|---|---|
| A log window returns nothing although the service is busy. | A timestamp without a zone is read in the zone of the client. | Write `Z` or an offset, or use a relative window. Prove the window with a query that must return lines. |
| Everybody is logged out exactly one session length after login. | The client stored the expiry at login. The server moves it on each request. | Take the expiry from the server again, or let only the server decide. |
| A valid login fails, a new password does not help. | The clock of the server is off, so tokens are born expired or not yet valid. | Compare the clocks before you reset anything. |
| A confirmation window counts as over at first sight. | The timestamp of a condition moves when the status changes, not when the reason does. | Keep your own "first seen with this reason". |
| "Hourly" work does not happen for the first hour after each deploy. | A ticker fires after the first interval. With frequent deploys it may never fire. | Run one pass at start, or store the last run and compute the next. |

## Retries, queues and loops

| How it shows | Why | What to do |
|---|---|---|
| "Retry" returns 202 and nothing moves. | The new object has a name made from its content, so the patch writes the value that is already there and no event is sent. | Write a changing "requested at" field with the retry. Compare the version of the object before and after. |
| Every retry of a failed install fails with "name in use". | The failed attempt left the release behind, and the retry takes the path for a new one. | Look at what exists first, then choose install, upgrade or refuse. |
| A job is registered, compiled, tested, and never runs. | The scheduler copied its list at start, before the registration. | Register before start. Assert on the list of running jobs. |
| A repair loop runs for months and finds nothing. | Its query selects by a marker that the broken case never gets, or an early return sits in front of it. | Run the query by hand against one known broken object. Log the reason of each early return. |
| A safety check blocks cleanup for ever once there is enough garbage. | It compares live objects with all stored rows, and the garbage is part of the second number. | Fence by age per row, not by a ratio over the table. |
| A brand-new object is cleaned up as stranded. | "Ready" is set before the follow-up steps run, and the sweep takes ready for finished. | Record the end of the follow-up steps, and let the sweep read that. |
| A restart in mid-operation leaves "failed: context canceled". | The shutdown was treated like a failure of the work. | On a cancelled context keep the state "in progress" and let the next owner resume. |
| An alert or a flag never clears after a restart. | The recovery branch depends on what this process remembers. | Compute recovery from stored state: walk the open alerts and test each again. |

## Caches, health and errors that lie

| How it shows | Why | What to do |
|---|---|---|
| A setting is changed and the read still shows the old value. | A shared cache with a fixed lifetime, not invalidated by the write. | Invalidate on write. In a check, wait longer than the lifetime before you believe a negative. |
| 404 "not found" after several seconds, found on the next try. | The handler turns every error of the store, timeouts included, into 404. | 404 only for a confirmed absence. Look at the duration before you believe one. |
| "No free addresses" while most are free. | The service that checks each candidate was down, so all of them failed the check. | A separate error for "could not check", and stop after a few failures in a row. |
| One endpoint answers 503, and soon every endpoint fails. | The proxy is set to count 503 as a sick replica and takes all of them out, one after another. | 503 only when leaving the rotation is what you want. |
| "Connected: true" for a host that is switched off. | The flag is set at connect and nobody clears it. | Judge by the age of the last heartbeat. |
| Every part is healthy and the feature does not work. | The checks look at processes. The object that joins them is missing. | Check the capability: write and read something through it. |
| The pool is "almost full" while idle. | The threshold is a fixed margin, `max - 5`, and the maximum is 5. | Test thresholds with the smallest real configuration. Alert on wait time. |
| A download is cut, and the client takes it for complete. | The failure came after the headers were sent, and the recovery code closed the stream cleanly. | Read the first page before the headers. Abort the connection, or end with a marker the client checks. |

## Tests that lie

| How it shows | Why | What to do |
|---|---|---|
| "No event was sent" passes. | The insert into the test table fails for another reason and the sender swallows the error. | In the same suite, assert once that an event does arrive. |
| "The query was never made", but it was. | A SQL mock compares strictly: an empty string is not null, a transaction it was not told about is refused, the order of columns counts. The code swallowed that error. | Return the error of the mock, match nullable arguments loosely, expect begin and commit, test the value in the pure function. |
| "Called cancel, or the state is cancelled" is always true. | The test itself wrote that state while arranging. | Read each branch of an "or" and ask if the test could have made it true. |
| "Shows 0" passes although the page crashes on data. | Empty looks like not loaded yet. | Wait for something that exists only after the load. |
| The removal works in the test and not in production. | The fake implements what the real client gets wrong. | Test the body the real client sends, or run against the real server. |
| Code was broken on purpose and the test stayed green. | The replacement matched nothing, or the result did not compile and nobody saw it. | Diff the file and build it before you read the test result. |
| The race never shows in tests. | The fake finishes a rollout in the instant it starts. | Let the fake pass through the states in between. |
| The test passes locally and fails in the container. | The container runs as root, which ignores file permissions. | Skip that one assertion for root, and say so in the test. |

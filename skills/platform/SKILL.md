---
name: platform
description: "Use to deploy, roll back or release, and for CI, Kubernetes, Helm, Terraform, secrets, certificates and production: rules for delivery, with the proof each claim needs."
---

# Platform

For pipelines, clusters, hosts, releases and environments. The code of the services is in the `backend` skill. Proof on a running environment, point by point, is the `proof` skill.

Open [traps.md](traps.md) when a check is green and the thing does not work, when a check is red and nothing changed, when an empty output is about to become a conclusion, and before work on TLS, DNS, networks, containers, a chart or a controller.

## Short list

- Merged is not live. Say which of four states a change is in (in a pull request, merged, on a test environment, in production) and give the proof for that state.
- Ask the running thing what it runs: the image digest or the commit it reports, on every replica. A tag, a manifest and a "deployed" message say what was wanted.
- Change an environment through git and its pipeline. A change by hand is undone by the next run, or stays and is known to nobody.
- Three things look like a pass and are none: an empty output, a skipped job, and an exit code taken behind a pipe. Make the check find something you know is there before you believe that it found nothing.
- Before a rollout, write down the order of the services, how you get back, and which step has no way back.
- A pod that is ready has only answered its probe. Check the function from outside, through the same address and proxy as the users.
- A red check may be red on the base branch too: compare first. When it is yours, fix the code. Never raise a baseline, skip a test or add a retry to get to green.
- A backup exists when a restore from it was tried. The backup next to it may belong to another system, or miss the key that opens it.
- Production is read only until the owner says yes to that one command. Show the exact text, wait, run only that.
- Print whether a secret is there, or its hash, never the value. That covers config files, process arguments and debug output.

## The state of a change

| Word | Proof | What does not prove it |
|---|---|---|
| in a pull request | the link, and the head commit that the remote reports | a local commit, a push whose output nobody read |
| merged | the commit is an ancestor of the freshly fetched target branch: `git merge-base --is-ancestor <sha> origin/main` | a comment "fixed in ...", a status set to done, a commit on somebody's branch |
| on a test environment | each replica reports a commit that contains the change, and the changed behaviour was seen there | a green deploy job, a new tag, a version string that a file supplies |
| in production | the same, per site: they are often on different versions | "it was in the release" |

- A pull request that was squashed, picked or force-pushed has other commits than you remember. After the merge, look for your lines in the target branch.
- A merge without an image happens: the build failed, was cancelled by the next merge, or skipped the path. Find the image for that commit before you deploy it.
- "Works on the test environment" needs a word on what differs there: data, scale, flags, certificates, the proxy in front.

## One way in

- Look for who owns an object before you touch it: a GitOps controller, a chart, an operator, a configuration tool. Change the source it reads, or the owner writes your change away on its next round.
- A hand change in an emergency is allowed with the owner's yes. Write down the old value, and open the pull request with the same change at once: the next render of the file removes everything that is not in git.
- Generated files, seeds and mirrored charts have a source. Search the repository for a second copy of what you change, and find out which one the environment reads.
- A timer inside a service starts on the next deploy by anybody. When you merge one on a shared environment, say when it fires and what it touches. No agreement about who may deploy holds it back.

## What really runs

- Compare digests, not tags. A tag can move, and a node with the old image in its cache may never pull again. For an image with several architectures there is a digest of the index and one per platform: compare the same kind.
- Prove both sides: the new commit is found and the previous one is not. The second half rules out "nothing changed".
- Ask every replica by name. Behind a load balancer one answer describes one replica, and work that only the leader does shows only there.
- Accept a positive form only: status 200, valid JSON, a commit of 40 hex characters that is the expected one. "Different from before" is also true for an error page during the restart.
- For a web page, fetch the file that holds the change, compare its length with the header, and search it for a string that only the new code has. The main bundle can stay the same when a part that loads later changed.
- After a change of a setting, read it from the process, since many are read once at start.

## Rollout and the way back

1. **Order.** Reader before writer: first the service that accepts the new field, then the one that sends it. Migrations that add go before the code, migrations that remove go a release later. Write the order into the pull requests.
2. **Way back.** For each step: the version to return to, and whether that version can read what the new one has written. Data migrations, format changes, major versions of a database and rotated keys usually cannot go back. There the way back is a tested restore, and the decision belongs to the owner before the start.
3. **Look before.** Is an upgrade, a migration or a backup running that a restart would kill? Is somebody else deploying? On a shared environment one deploy runs at a time, and a rollout in progress is finished or taken back before the next one starts.
4. **Gate.** Readiness covers what the replica needs to serve, and leaves out what all replicas share: one slow database would otherwise remove them all at once. Liveness restarts only what a restart repairs.
5. **Watch the finish.** Done means that the wanted number runs the new version, no old replica is left, the leader has taken its lease, and the changed function was used once. Leave time for the loops that run every few minutes or hours.
6. **Clean up.** Everything you create for a test carries your prefix and is deleted at the end, with the disks, addresses, DNS names and backups it left. List what stays and why.

**An app in a store** has no quick way back, because people keep the version they have for months.

- The service accepts the oldest app version you still support before the new app is sent in, and after it too.
- Agree on the way back before you send it: stop a release that goes out in stages, send an update for a fault that is only in the JavaScript, or raise the lowest version the app accepts. That switch has to be in the app before you need it.
- Before an upload look in the store for a build with that number. Uploading and sending in need the owner's yes, each.

## CI that tells the truth

- For each green, name the lane and the job that covered the change. Pull request, merge queue, base branch and nightly often run different things, and "skipped" counts as passed for a required check.
- Read the log for the name of your test: a hand-kept list of names or a build tag can leave it out. A lane that ran nothing, or ran another commit, is also green, often in a few seconds: read the list of steps and the commit in the log.
- When a check is red, find out which of four it is: your change; red on the base branch as well (compare the last runs there); the machine (no test failed by name, several unrelated jobs died together, a download broke); or a test that comes and goes. The last needs proof: your change does not reach it, and it failed the same way without your change, in an earlier run or in a loop on the base branch. Without that proof it is your change. Only the last two are run again, once, with the reason written down, and the owner hears of the test.
- A check that has been red for weeks tells nothing about anything. Repair it or take it out of the required list, and say so: people learn to merge past red.
- A baseline goes down only, in the change that earns it, measured on the merged tree with the tool and version that CI uses.
- List the checks with paging, and count the ones that have not finished. "No failures in what I got back" is true for an incomplete page.
- A check on a pull request saw the base as it was then. Two green changes can be red together: use the merge queue, or merge the base in and run again before the last step.
- Lint and generators give other results in another version. Pin them, and read the version from the binary's build information, because `--version` is sometimes a constant.

## Secrets and certificates

- A secret has one home, one owner and a date when it ends. Everything else refers to it. In a log or a message goes its name.
- Rotate with overlap: accept old and new, move the users, check that nobody uses the old one, remove it. Restart what read it at start.
- Look for secrets before a push, not after: a scanner such as `gitleaks` over the new commits, and the push protection of the host where it has one.
- A value that was printed is burned: rotate it, also when "only the build log" saw it.
- For a certificate check four things from the client's side: the names in it, the whole chain, the end date, and which file the process has loaded. Two directions of a connection have two certificates, and one can expire while the other still works: a client reports in, but calls to it fail. Check both directions, and alert on each.
- Alert on days left, measured on the served certificate and not on the stored one.

## Stateful systems

- Before an upgrade: read the notes of every version between, find the steps that cannot be undone, take a backup with everything needed to open it (keys, identity, configuration), and restore it once into an empty place.
- "Backup healthy" may mean "backup not expected". Look for the newest object, its size and its age.
- Switching the place where backups go usually makes the older ones invisible. Copy them, or keep the old place readable until they expire.
- Change members of a quorum one at a time, and wait until the new one has caught up. Before you replace the last healthy member of anything, find out what the replacement needs from it.
- After the upgrade, look at what the tool does not touch: add-ons, manifests and clients that were installed once and stay on the old version.

## Operators and controllers

- Keep apart what is wanted, what was accepted, and what is true. A stored resource with the right content can be refused by the system that applies it, so read its status and last error.
- `observedGeneration` says that the controller has seen the change. Counters next to it may still describe the previous round. Take "finished" from a condition stamped with this generation, with no surplus replica left.
- Reconcile from what exists, not from what you remember. The process can die after any line and must go on from there.
- A finalizer needs a way out for the case that the other side is already gone, or the object stays in deletion for ever. Removing one by hand leaks what it protected: list that first.
- Identify by a key that survives a move, a restore and a re-creation. A UID does not, and a cleanup that compares UIDs then sees every object as an orphan.
- When you change the meaning of "ready", look for everyone who reads it. Often a dangerous action is held back by it.
- Repair drift only in fields you own, and log what you changed. Two owners of one field undo each other for ever.

## Capacity and limits

- At a restart of everything, all pools open at once. Replicas times pool size, during a rollout with old and new together, has to fit under the connection limit of the database.
- A percentage of a small number rounds to zero: a third of three machines may mean "none may be unavailable". Work out the number for the smallest installation.
- Set requests from measured use. A limit on memory kills, a limit on CPU slows down, and a slow probe then looks like a dead process.
- Two copies protect only when something forces them onto different machines. A preference does not.
- Before you create on a shared environment, look at what is free: addresses, cores, disk. Afterwards a full environment looks like a bug in your change.

## Production

- Reading is allowed when it changes nothing and costs little. A heavy query, a log level, a restart "to see" and a request that you expect to be refused are writes.
- One yes covers one command on one site. When the text changes, ask again.
- A refusal by a guard, a policy or a person is an answer. Report it and go on with the rest; a second way to the same effect is the same request.

# Traps in platform work

Each row cost somebody hours. Read the group you are working in. Databases, JSON, queues and mocks are in the traps of the `backend` skill, when it is installed.

## Ten questions before "it is there" or "it is not there"

1. When was this read, on whose clock, and what was running at that moment?
2. Does the same check find a case that I know exists?
3. Can it return the other answer at all?
4. What was the value before my change?
5. Is this the field that differs, or the one that is easy to count?
6. Whose exit code is this?
7. Do I read the thing, or a text about the thing: a tag, a comment, a changelog, the name of a guard?
8. Is what I see the effect of my own action, or of somebody else's?
9. Did it look and find nothing, or did it return before it looked?
10. Could it have failed today, or has my fix removed the only case that would show it?

Write the checks and the expected results down before the work. A check that can no longer run is noticed only when it is on a list.

## Shells and pipes

| How it shows | Why | What to do |
|---|---|---|
| The build failed, `$?` is 0. | `make test \| tail` returns the code of `tail`. The same goes for `cmd \| head && echo ok`. | Write to a file, read `$?` on the next line, then look at the file. In scripts use `pipefail`. |
| The exit code prints as nothing and looks fine. | `PIPESTATUS` is bash. In zsh the array is `pipestatus` and starts at 1. | Leave out the pipe. |
| "No callers left", but there are some. | zsh stopped at `--include=*.go` without quotes, and the search never ran. Or `\b` means nothing to `git grep -E`, as on macOS. | Quote globs. Use `git grep -w`. First run the search for a word that must be found. |
| `set -e` installs an empty crontab. | `crontab -l \| grep -v x` returns 1 when there is no crontab yet, and the subshell ends before the new line is written. | Allow that failure, then read the crontab back. Test on a machine where the thing does not exist. |
| Two commands sent together work in the wrong folder. | They share one shell or one working directory. | `git -C`, `make -C`, absolute paths. |
| A remote command prints nothing. | `ssh` joins its arguments and the remote shell parses them again, so quotes and brackets are lost. | Send a script on standard input. End each remote command with a marker. Check a copied file by size and hash. |
| `jq -r '.x // "none"'` gives an empty value, and "changed" is reported. | On an HTML error page jq prints nothing at all, so the default does not apply. | Check status and format first, then the value. |
| A script says "installed" and nothing is. | The message is simply the next line. | Read the result back and exit with an error when it is missing. |

## Checks that lie

| How it shows | Why | What to do |
|---|---|---|
| A list with 50 entries, and all is well. | It was the first page. | Ask for the page size, compare with the total, loop to the end. |
| The average is fine and users complain. | The mean hides the tail, and the sum over all sites hides the one that is broken. | Look at the 95th and 99th percentile and the maximum, per site and per endpoint. Never average percentiles. |
| A failure is not in the log you filtered. | The filter keeps only the lines you expected. | Count all lines first. Filter out what you know and read the rest. |
| The log file is empty, so "the test did not run". | The download failed and the error went to another stream. | Check that the file has lines before you search it. |
| A string is not in the binary, although the code is. | Compilers cut short constants into instructions, and joined strings are built at runtime. | Search for the full commit hash, and compare with a binary that lacks the change. |
| "Before" shows the state after. | The timestamp was printed locally, the value was read seconds later over the network. | Take time and value in one command on the measured machine. |
| A fault is "cluster wide", or "only here". | The observer runs on the broken node, together with everything it measures. | The same probe at the same time from each node. |
| A half-finished rollout looks like a defect. | It was read during the change. | Read again when it has settled, before you write the ticket. |
| The build information is right and the old code runs. | It is read from the checkout, or answered by another service behind the same address. | Ask the process itself, and check the name of the service in the answer. |
| `RestartCount` is 0 after a restart. | It counts only restarts by the runtime, not a stop and start or a new container. | Read the start time. |
| A command of the forge talks about another project. | It takes the repository from the current folder. | Give the repository explicitly and print the link with the result. |
| A guard has never complained. | It has never run: wrong folder, missing metadata, no caller. | Feed it one bad case. |

## CI

| How it shows | Why | What to do |
|---|---|---|
| Green in four seconds. | No step ran, or the run took another commit. | Read the list of steps and the commit in the log. |
| The new integration test is green, and was never executed. | The job runs a hand-kept list of names, or a build tag leaves the file out. | Search the log for the name of the test. |
| Green on the pull request, red after the merge. | The gate is skipped on pull requests and runs only in the merge queue, and somebody merged past the queue. | Read the triggers of each required check. Merge through the queue. |
| Format, lint and build are red, the tests are green. | All three download packages first, and the registry was down. | Search for the network error, run once more, leave the code alone. |
| "Tests failed", and no test has failed. | The runner killed a silent container, hit the total time, or could not start it. | Count the failures by name. For long silent steps print a sign of life. |
| The end-to-end job is green with failures in the log. | `\| tee` without `pipefail`. | Set `pipefail` in the workflow. Judge old runs by the summary line. |
| Nightly tests fail before the first test, for weeks. | `sudo` or a container drops the environment, and with it the credentials. | Pass the variables on by name. Alert when a scheduled run fails. |
| The pull request is merged without your last commits. | The author force-pushed over them, or the push went to a branch that was merged a minute earlier. | Check that your commit is an ancestor of the target after the merge. |
| "Everything up-to-date" right after a commit. | The commit is on a detached head, or on another branch than the one you named. | Look at the current branch before you push. |
| A picked commit does not compile on the release branch. | It also sorted the imports, and one of them belongs to a feature that is not there. | Build after each pick. Search the added lines for names missing on the target. |
| The regenerated file differs everywhere. | Another version of the generator, or random key order. | Generate without a change first and expect no difference. Else take the file from the CI job. |

## Containers

| How it shows | Why | What to do |
|---|---|---|
| The image is rebuilt, the container runs the old code. | The build has another tag than the one the service uses, or "up" sees no change, or it pulls the tag again and overwrites yours. | Use a tag that is unique per commit. Compare the image id of the running container. |
| A file mount turns out to be an empty directory. | The source was missing, so the runtime created a directory there. | Make sure that the file exists before the start, or use the mount form that fails. |
| 403 for every page after a copy. | The copy kept the narrow permissions of the build user, and the worker of the web server is another user. | Set read rights after the copy, then fetch a page from outside. |
| A service does not start after a reboot, "no such file or directory". | Its folder lies under `/run`, which is empty after each boot. | Create it at start, not only at installation. |
| Everything is "unhealthy", yet it answers. | The runtime itself cannot start the check command. | Run a trivial command in a container. When this fails too, look at the host. |
| Monitoring was silent for days. | The collector was stopped by hand, and the restart policy `unless-stopped` leaves it down after a reboot. | Alert on missing data, from outside. |

## Networks, DNS and TLS

| How it shows | Why | What to do |
|---|---|---|
| Ping works, small requests work, a TLS handshake hangs. Only between two hosts. | The path carries smaller packets than the interface promises (tunnel, overlay), and the "too big" message is lost. | Test with a full-size packet that must not be split. Lower the MTU, or clamp the MSS. |
| After a reboot, machines on different hosts do not see each other. | The tunnel was set up by hand and never made permanent. | Put it into the system configuration, and reboot once as a test. |
| Connected clients stay, new ones are refused. | The path changed at the proxy or firewall, and old connections survive until the next restart. | Always test with a new connection, from outside, on the real port. |
| "Bad certificate" from every client after a rollout. | The new version serves a default certificate, or one without the name the clients use. | Stop at start when the configured one cannot be loaded. Look at the names in the served certificate. |
| A client reports in, but calls to it fail. | The certificate of the other direction has expired. | Check both directions, and alert on each. |
| `curl` works, the service says "unknown authority". | The private authority is on your machine, but not in the image or in the generated client configuration. | Put the authority where the client reads it, and test from inside the container. |
| Name resolution fails for the whole cluster. | All DNS replicas are on the one node with a broken resolver. | Force them apart. Ask from each node. |
| An address is free in the pool and in use on the network. | Something outside the pool took it. The allocator offers it again after every refusal. | Exclude what is really in use, and let a refused address rest. |

## Kubernetes, Helm and GitOps

| How it shows | Why | What to do |
|---|---|---|
| "No matches for kind", although the definition is in the same file. | The client looks up all kinds before it applies the first document. The rest is applied all the same. | Two applies, with a wait until the definition is established. |
| A field you set is gone, without an error. | The installed definition is older and drops unknown fields. | Update the definition with the controller. Read the object back, or use strict validation. |
| Helm says "another operation is in progress", or "name in use". | An interrupted run left the release pending, or a failed removal left it installed. | Read the status of the release first, then decide between rollback, upgrade and removal. |
| A resource of a release was deleted or scaled by hand, and Helm still says "deployed". | The status describes the last run, not what lives in the cluster. | With Helm 3, an upgrade to the same version puts it back. Fields the chart does not render stay as they are, and so do hand changes in custom resources. |
| The namespace does not exist when the secret is written. | The step runs before the installation that creates it. | Create the namespace in the step that needs it first. |
| A manifest applied again and again is always "configured". | Some versions of the client print `creationTimestamp: null` in a dry run. | Remove that line. Prove "no change" with a second run. |
| Pods never appear, and no pod is pending either. | Admission refuses them, for example by the security level of the namespace. | Read the events of the ReplicaSet or StatefulSet, not of the pods. |
| A pod is ready and nothing is reconciled. | Probes answer while the process waits for the leader lease. | Wait for the lease in the log or in the lease object. |
| Automatic repair of the only machine in a group blocks for ever. | The dead one is needed to finish its own removal. | Try the repair with one machine. Give removal a path that works without it. |
| A cluster was moved and the cleanup deletes living machines. | All UIDs are new, and the tags carry the old ones. | See the rule on keys under "Operators and controllers" in the skill. |

## Configuration tools and environments

| How it shows | Why | What to do |
|---|---|---|
| A playbook ends with 0 and an empty summary. | The chosen tag is on the inner tasks only, so the include was skipped. | An empty summary is a failure. Apply the tag to the include as well. |
| A setting disappears every few weeks. | It was added by hand to a file that a tool renders. | Put it into the template. Search the host for backup copies made by hand: they show the habit. |
| A request that works on one try fails on the next. | One replica has another environment. | Compare the environment of all replicas, by hash for secrets. |
| A guard was to be tested, and the change went through. | The request was valid. | Read the order of the checks in the code, or use an object of your own. Note the old value first. |
| The documented command does not exist. | It was written from memory. | Run each command once before it goes into a runbook, or mark it as not tried. |

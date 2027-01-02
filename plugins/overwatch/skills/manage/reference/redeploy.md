# One deploy of the test environment

For the `ow-redeploy-<HHMM>` worker. This page holds what is true for every environment. What is special to
yours stands in the owner's runbook, `$STATE/redeploy.md`: which file or pipeline deploys, how an image is
named, how a service says which commit it runs, what is allowed to fail once. `ow init` puts a skeleton there.

## Rules

- One deploy at a time. The manager holds the deploy row of Owner locks for you. Leave the pause the runbook
  names between two deploys, and stay out of every open TESTING window.
- One change carries all the commits you were given.
- The pipeline deploys, never your hand on the server, also when the pipeline is red.
- Production is not yours.

## Steps

1. For each commit find the image that was built from it and take its fixed name, never a tag that moves. No
   image yet: wait for the build before you merge anything.
2. Change the one place where the versions of the environment stand. One file, one commit, one pull request.
3. Checks green: merge the way the runbook allows. Find the run that really deploys: a short green run beside it
   often does something else.
4. A failure the runbook calls transient is run again once. A second failure is PARKED.
5. Ask the running services, all replicas, which commit they run. Expect a short time of 503 after a restart.
   For a user interface compare the served file with the build.
6. `ow notify "LIVE <repo> <sha7> deploy #<pr>"` for each repository, with the commit the service reported:
   `ow done-gate` reads these lines, and a remark on one makes it a no. Then DEPLOYED to the manager and LOCK-RELEASE.

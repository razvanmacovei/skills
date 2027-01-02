# CLAUDE.md

<!-- For one repository, about one page. Only what a session cannot see in the code. Delete this line. -->

[One sentence: what this is and who uses it.]

## Before a pull request

The checks that run on a laptop, in this order:
```
[lint of the touched files]
[tests of the touched package]
[secrets in the new commits, where gitleaks is installed: git rev-parse --verify --quiet origin/<default branch> && gitleaks git --log-opts="origin/<default branch>..HEAD"]
```
CI runs the rest: [the lane that decides, and what it does not cover].

## Rules the code does not show

- [a convention that differs from the default of the language, with the reason]
- [who else reads this field, route or table]

## Known pitfalls

- [how it shows]: [why], [what to do]

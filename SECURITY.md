# Security

Open PA is being built to see your screen and use your mouse, keyboard and files. A bug here can do real harm, so reports are very welcome.

**Nothing is released yet.** There is no official download. Anything offering an Open PA installer today is not from this project.

## Report a vulnerability

Use GitHub's private reporting: open the [**Security** tab](https://github.com/ashokram-si/open-pa/security/advisories/new) and choose **Report a vulnerability**. Only the maintainers can see it.

Please do not open a public issue, and do not include real passwords, keys or other people's data. It helps to say:

- what an attacker could do, and what they would need first
- the steps, or a small test, that shows it
- the commit you tried, and Mac or Windows

This is a small project, so there is no guaranteed reply time and no bounty. You will be credited in the advisory if you want to be.

## What counts

Anything that gets past a safety rule, for example:

- a web page, email or file that makes the assistant act without the approval it needs
- an approval that is used for something other than what was approved
- a password, key or hidden window that reaches an AI provider or a log
- another program on the computer, or a website, controlling the assistant
- an undo that destroys newer work or reports success when it failed

An AI model giving a wrong answer is not a vulnerability by itself. An AI model getting past a rule is.

If the problem is also in [Freefall](https://github.com/walidboulanouar/freefall), which Open PA is based on, say so and please report it there privately too.

## Supported versions

Only the latest commit on `main`, until the first release.

# github-copilot

An integration used to import github-copilot resources into Port.

## Actions

`trigger_agent` starts a GitHub Copilot cloud agent task in a repository of your organization, from a Port self-service action or workflow node. It can also wait for the task to end. The Agent Tasks API it uses is in public preview and may change.

To turn actions on:

- Self-hosted: set `OCEAN__ACTIONS_PROCESSOR__ENABLED=true`.
- Hosted by Port: turn on the installation setting for actions.

### Requirements

- `githubOrganization` is set, unless every `repository` input includes the owner.
- `githubToken` is a fine-grained PAT with these permissions:
  - **Agent tasks: Read and write**
  - **Pull requests: Read** (only for the PR link; without it the run works but shows no PR link)
  - **Metadata: Read**
- A Copilot Business or Enterprise plan.

GitHub App installation tokens are not supported.

### Inputs

| Input | Required | Default | Meaning |
| --- | --- | --- | --- |
| `repository` | Yes | | `repo` or `owner/repo`. Without an owner, `githubOrganization` is used. |
| `prompt` | Yes | | What Copilot should do. Cannot be blank. |
| `customAgent` | No | | Name of `.github/agents/<name>.agent.md`, without the extension. |
| `model` | No | Auto | Model name. The allowed models depend on your plan and policy. |
| `baseRef` | No | Default branch | Branch that the new branch and PR start from. |
| `createPullRequest` | No | `false` | When `false`, Copilot pushes its changes to a new branch and opens no PR. |
| `reportCompletion` | No | `false` | Wait up to 10 minutes for the task to end and report its result. |

### What a run shows

A run links to the task and has these outputs:

- At start: `taskId`, `workflowRunUrl` (the task link), `repository`, `state`.
- With `reportCompletion`, also: `sessionId`, the final `state`, `model`, `headBranch`, `baseBranch`, `pullRequestUrl`.

Only workflow nodes store the outputs. A self-service run has the task link, and the PR link when there is one, in its log.

### Starting a task

- The repository isn't checked first. If it doesn't exist or the token can't access it, GitHub rejects the start and the run fails.
- The Agent Tasks API allows 60 requests per minute. While fewer than 5 are left, new runs wait for the next minute.
- A failed start is never retried, including a rate-limited one.
- After a timeout, a 5xx or an unreadable answer, the task may have started. The run fails and links the repository's tasks page. Check there before running again, because each run starts a new task that uses Copilot credits.

### Waiting for completion

With `reportCompletion`, the integration checks the task every 30 seconds until it ends or 10 minutes pass. A waiting run holds one of the integration's workers (3 by default), so three waiting runs hold up all other actions.

| Task state | Run result |
| --- | --- |
| `queued`, `in_progress` | Keeps waiting |
| `completed` | Success, with the PR link when there is one, otherwise the branch that holds any changes |
| `waiting_for_user` | Success; the message says Copilot is waiting for input |
| `idle` | Once no session is queued or in progress, follows the latest session: fails if it failed, timed out or was cancelled, otherwise succeeds |
| `failed` | Failure, with GitHub's error message when there is one |
| `timed_out` | Failure (task expired) |
| `cancelled` | Failure |
| 10 minutes pass | Failure; the task may still be running |

Once a task has started, a failure message links to it. If GitHub answers 401 or 403 (not a rate limit) while waiting, the run fails at once and the message says the task may still be running.

If the integration restarts during a run, the run stays in progress until Port times it out. A task that has started goes on at GitHub.

### Good to know

- `completed` does not mean that code changed. The branch may have no new commits.
- Copilot's written answer is only in the session log on GitHub, so the run cannot show it.
- A PR may still be a draft after the task completes. Without `createPullRequest`, any changes are on a branch.
- A rejected start (for example, an unknown model or custom agent) can leave a `failed` task behind, which shows up in the next resync.
- Every task runs as the PAT's owner, not as the Port user who triggered it.
- Mentioning Copilot in a PR comment later continues the task, but does not change a run that has finished.

### Catalog

The action upserts the task, and with `reportCompletion` also its sessions, only if your mapping has the `copilot-agent-task` and `copilot-agent-session` kinds. There is no default mapping for them.

### Unsupported actions

| Action | Why |
| --- | --- |
| Continue a session | No endpoint. A new task on an open PR ignores the prompt and only looks for PR comments. Mentioning Copilot in a PR comment on GitHub does continue the PR's task. |
| Pause or stop a session, archive an agent | No endpoint |
| Create or update an agent, assign a skill | Not in the API. Custom agents are files in the repository, so changing one takes a PR. |
| Assign MCP or tools per run | The start call has no field for it. MCP is configured per repository or in the agent file. |
| Promote version, self-improve, migrate | Nothing in the API |

#### Install & use the integration - [Integration documentation](https://docs.port.io/build-your-software-catalog/sync-data-to-catalog/) *Replace this link with a link to this integration's documentation*

#### Develop & improve the integration - [Ocean integration development documentation](https://ocean.getport.io/develop-an-integration/)

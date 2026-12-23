# github-copilot

An integration used to import github-copilot resources into Port.

## Actions

`trigger_agent` starts a GitHub Copilot cloud agent task in a repository of your organization, from a Port self-service action or workflow node. It can also wait for the task to end. The Agent Tasks API it uses is in public preview and may change.

To turn actions on:

- Self-hosted: set `OCEAN__ACTIONS_PROCESSOR__ENABLED=true`.
- Hosted by Port: turn on the installation setting for actions.

### Requirements

- `githubOrganization` is set.
- `githubToken` is a fine-grained PAT with these permissions:
  - **Agent tasks: Read and write**
  - **Pull requests: Read** (only for the PR link; without it the run works but shows no PR link)
  - **Metadata: Read**
- A Copilot Business or Enterprise plan.

GitHub App installation tokens are not supported.

### Inputs

| Input | Required | Default | Meaning |
| --- | --- | --- | --- |
| `repository` | Yes | | `repo`, `owner/repo`, a GitHub URL, or a whole Port entity (its `identifier` is used). The owner, if given, must be `githubOrganization` (case-insensitive). |
| `prompt` | Yes | | What Copilot should do. Cannot be blank. |
| `customAgent` | No | | Name of `.github/agents/<name>.agent.md`, without the extension. A full path is reduced to the name. |
| `model` | No | Auto | Model name. The allowed models depend on your plan and policy. |
| `baseRef` | No | Default branch | Branch that the new branch and PR start from. |
| `createPullRequest` | No | `false` | When `false`, Copilot pushes its changes to a new branch and opens no PR. |
| `reportCompletion` | No | `false` | Wait for the task to end and report its result. |
| `timeoutSeconds` | No | `1800` | How long to wait, from 1 to 6000. Only used with `reportCompletion`. |

An optional input that is left empty counts as omitted.

### What a run shows

A run links to the task and has these outputs:

- At start: `taskId`, `url`, `repository`, `state`.
- With `reportCompletion`, also: `sessionId`, the final `state`, `model`, `headBranch`, `baseBranch`, `pullRequestUrl`.

Only workflow nodes store the outputs. A self-service run has the task link, and the PR link when there is one, in its log.

### Starting a task

- Looking up the organization and repository gives up after 60 seconds, before anything is started.
- A rate-limited start is retried up to 3 times. No other start error is retried.
- After a timeout, a 5xx or an unreadable answer, the task may have started. The run fails and links the repository's tasks page. Check there before running again, because each run starts a new task that uses Copilot credits.
- A restart while the task is being started fails the run the same way: check the tasks page first.

### Waiting for completion

With `reportCompletion`, the integration checks the task every 30 seconds until it ends or `timeoutSeconds` passes. A waiting run holds one of the integration's workers (3 by default), so three waiting runs hold up all other actions.

| Task state | Run result |
| --- | --- |
| `queued`, `in_progress` | Keeps waiting |
| `completed` | Success, with the PR link when there is one, otherwise the branch that holds any changes |
| `waiting_for_user` | Success; the message says Copilot is waiting for input |
| `idle` | Once no session is queued or in progress, follows the latest session: fails if it failed, timed out or was cancelled, otherwise succeeds |
| `failed` | Failure, with GitHub's error message when there is one |
| `timed_out` | Failure (task expired) |
| `cancelled` | Failure |
| `timeoutSeconds` reached | Failure; the task is still running |

Once a task has started, a failure message links to it. If GitHub answers 401 or 403 (not a rate limit) while waiting, the run fails at once and the message says the task may still be running.

If the integration restarts while waiting, the run fails with the task link, and the task goes on at GitHub. If the process is killed instead, the run stays in progress until Port times it out. Without `reportCompletion`, a restart after the task has started still leaves the run successful.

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

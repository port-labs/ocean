# Contributing to Ocean

Thank you for considering contributing to our data integration framework! Your contributions play a crucial role in improving the functionality, scalability, and usability of the framework. This readme aims to explain the difference between contributing to the framework itself and contributing a new integration.

When contributing to this repository, please first discuss the change you wish to make via issue,
email, or any other method with the owners of this repository before making a change.

Please note we have a code of conduct, please follow it in all your interactions with the project.


## Contributing to the Framework

Contributing to the framework involves actively participating in its development and improvement. By contributing, you can help enhance its core features, fix bugs, optimize performance, and ensure compatibility with various data sources and formats. Here are some ways you can contribute to the framework:

1. **Feature Development**: You can propose and implement new features that align with the framework's objectives. Whether it's introducing advanced data transformation capabilities, supporting new data storage systems, or improving the user interface, your ideas and contributions are valuable.

2. **Bug Fixes**: If you encounter any bugs or issues while using the framework, you can contribute by investigating the problem, identifying the root cause, and submitting fixes. By addressing these issues, you ensure a more stable and reliable framework for all users.

3. **Performance Optimization**: Improving the framework's performance is always a priority. You can contribute by optimizing algorithms, reducing resource usage, and implementing caching mechanisms, resulting in faster and more efficient data integration processes.

4. **Documentation**: Clear and comprehensive documentation is crucial for users to understand and leverage the framework's capabilities. You can help by improving existing documentation, writing new guides, and providing code examples that demonstrate various integration scenarios.

5. **Code Reviews**: Reviewing code submissions from other contributors is an essential part of maintaining code quality. By participating in code reviews, you can provide feedback, suggest improvements, and ensure adherence to coding standards.

## Contributing a New Integration

Apart from contributing to the framework itself, you can also contribute by adding new integrations to expand its compatibility and usefulness. Integrations allow the framework to connect with different data sources, APIs, and services. Here's how you can contribute a new integration:

1. **Integration Proposal**: Start by proposing the integration you would like to add. Provide a clear description of the data source or service, explain how it aligns with the framework's goals, and outline the benefits it would bring to users.

2. **Integration Implementation**: Once your proposal is accepted, you can begin implementing the integration. This involves writing code to establish connections, retrieve data, and handle any necessary authentication or authorization mechanisms.

3. **Testing and Documentation**: Thoroughly test the integration to ensure its reliability and functionality. Additionally, document the integration by providing usage instructions, configuration details, and any specific considerations users should be aware of.

4. **Integration Submission**: Finally, submit your integration code and documentation to the framework's repository for review. Collaborate with other contributors to address feedback and make any necessary improvements. Ensure that the integration is submitted as a `beta` version. This allows for a period of testing and feedback, ensuring that any potential issues can be identified and addressed before the integration is released as GA.

By contributing a new integration, you enable users of the framework to seamlessly integrate with additional data sources and services, expanding its versatility and usefulness.

### Outbound HTTP (integrations)

SaaS-hosted integrations must not bypass Ocean's outbound controls or leak untrusted HTTP bodies into logs.

- Use `from port_ocean.utils import http_async_client` or `OceanAsyncClient` from `port_ocean.helpers.async_client` for all third-party HTTP. Do not use `httpx.get`/`post`, raw `httpx.AsyncClient()`, or `requests` in integration code.
- `on_start` / connectivity checks must call the same async client (for example `await http_async_client.get(...)`), not one-off httpx helpers.
- On HTTP errors, log status code, method, and URL. Avoid logging full `response.text` (SSRF probes and customer error pages can end up in observability backends).

## Pull Request Process

1. Ensure any install or build dependencies are removed before the end of the layer when doing a
   build.
2. If your PR changes an integration under `integrations/` or the Ocean framework under
   `port_ocean/`, declare how the change should be released using one of the following options:

   **Option A — declarative release (recommended):** Add a release intent file (changeset) alongside
   your code changes:

   - Integration: `integrations/<name>/.ocean-release/<unique-name>.yaml`
   - Ocean core: `.ocean-release/core/<unique-name>.yaml`
   - Combined core + integration PR: `.ocean-release/core/<unique-name>.yaml` is enough for CI
     when the integration only changes because of core (it still bumps later when ocean is
     applied to all integrations). If the PR also has integration-specific work, add
     `integrations/<name>/.ocean-release/` for that work only and do not repeat the core
     changelog there.

   ```yaml
   bump: patch
   changelog-type: bugfix
   changelog: Describe the change
   ```

   `bump` must be one of `patch`, `minor`, or `major`. `changelog-type` must be one of `breaking`,
   `deprecation`, `feature`, `improvement`, `bugfix`, or `doc`.

   After your PR is merged to `main`, CI opens a follow-up PR with the version bump and changelog
   updates. Review and merge that PR to publish the release.

   **Option B — manual release:** Bump the version in `pyproject.toml` and add an entry to
   `CHANGELOG.md`. If you update both manually and add a release intent file, the manual changes
   take priority.

3. You may merge the Pull Request in once you have the sign-off of one of Port developers.

## Code of Conduct

### Our Pledge

In the interest of fostering an open and welcoming environment, we as
contributors and maintainers pledge to making participation in our project and
our community a harassment-free experience for everyone, regardless of age, body
size, disability, ethnicity, gender identity and expression, level of experience,
nationality, personal appearance, race, religion, or sexual identity and
orientation.

### Our Standards

Examples of behavior that contributes to creating a positive environment
include:

- Using welcoming and inclusive language
- Being respectful of differing viewpoints and experiences
- Gracefully accepting constructive criticism
- Focusing on what is best for the community
- Showing empathy towards other community members

Examples of unacceptable behavior by participants include:

- The use of sexualized language or imagery and unwelcome sexual attention or
  advances
- Trolling, insulting/derogatory comments, and personal or political attacks
- Public or private harassment
- Publishing others' private information, such as a physical or electronic
  address, without explicit permission
- Other conduct which could reasonably be considered inappropriate in a
  professional setting

### Our Responsibilities

Project maintainers are responsible for clarifying the standards of acceptable
behavior and are expected to take appropriate and fair corrective action in
response to any instances of unacceptable behavior.

Project maintainers have the right and responsibility to remove, edit, or
reject comments, commits, code, wiki edits, issues, and other contributions
that are not aligned to this Code of Conduct, or to ban temporarily or
permanently any contributor for other behaviors that they deem inappropriate,
threatening, offensive, or harmful.

### Scope

This Code of Conduct applies both within project spaces and in public spaces
when an individual is representing the project or its community. Examples of
representing a project or community include using an official project e-mail
address, posting via an official social media account, or acting as an appointed
representative at an online or offline event. Representation of a project may be
further defined and clarified by project maintainers.

### Attribution

This Code of Conduct is adapted from the [Contributor Covenant homepage](http://contributor-covenant.org), version 1.4,
available at [version](http://contributor-covenant.org/version/1/4)

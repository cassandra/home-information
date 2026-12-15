<img src="src/hi/static/img/hi-logo-w-tagline-197x96.png" alt="Home Information Logo" width="128">

# Contributing to Home Information

We welcome all kinds of contributions! Whether you want to use the software and share feedback, improve the code, or help with design and documentation, there's a place for you in this project.

Home Information is built by people who use it in their own homes, and the most valuable contributions come from that use: a problem you ran into, an idea for something you wish it did, or a check of a change on your own setup. Code is most welcome when it fixes or improves something you ran into yourself.

## Quick Start for New Contributors

**Want to jump in quickly?** Here's the fastest path to making your first contribution:

### 1. Try the Software (5-10 minutes)
- Follow the [Installation Guide](docs/Installation.md) to get it running
- Spend 15-30 minutes exploring the interface
- Note what works well and what could be improved

### 2. Join the Community (2 minutes)  
- Star the repository on GitHub
- Watch the repository for updates on issues and discussions
- Check out our [Roadmap](https://github.com/users/cassandra/projects/1/views/3?visibleFields=%5B%22Title%22%2C168603197%2C168748500%2C%22Assignees%22%2C%22Labels%22%2C%22Status%22%5D) to see where we're heading

### 3. Make Your First Contribution
Start from your own use of the software:
- Report a bug, a rough edge, or an idea from using it at home
- Help test changes on your real setup (see [Testers wanted](#testers-wanted))
- Improve the documentation where your setup didn't match it
- Fix something you ran into, or pick up an issue labelled [`open-to-contributors`](https://github.com/cassandra/home-information/issues?q=is%3Aissue+is%3Aopen+label%3Aopen-to-contributors)

## Ways to Contribute

### 🏠 User Contributions
*The foundation of open source - real users with real needs*

**What we need:**
- Test the software in real home environments
- Report bugs and usability issues
- Request features that would solve actual problems  
- Share how you're using Home Information

**Why it matters:** Software built without real user feedback often solves the wrong problems. Your experience using the software in your actual home is incredibly valuable.

**Getting started:**
1. Install and set up Home Information for your home
2. Use it for at least a week to organize some real information
3. Document what works, what doesn't, and what's missing
4. Create GitHub issues with your feedback, using the matching issue template

#### Testers wanted

Many changes can only be checked properly on a real install: a particular Home Assistant, Frigate, Immich or Paperless version, a camera, or an older iPad used as a console. The simulators used in development can't stand in for these and no one can check every permutation of all the variables. If you run Home Information with any of them, describe your setup in [GitHub Discussions](https://github.com/cassandra/home-information/discussions). You may be asked to try a change on your setup before it is merged. No coding is needed.

### Software Development
*For those who want to build the future of home information management*

Code contributions are most valuable when they come from your own use of Home Information: a problem you hit, or a feature you need. You will know how the change should behave, and you can test it on a real setup.

**What we need:**
- Bug fixes and performance improvements
- New features and integrations  
- Code quality improvements and refactoring
- Testing and CI/CD improvements

**Tech stack:**
- **Backend:** Django 5.2+, Python 3.11+
- **Frontend:** JavaScript (jQuery), Bootstrap 4, HTML/CSS
- **Database:** SQLite
- **Infrastructure:** Docker, Redis

**Getting started:**
1. Check [Development Setup](docs/Development.md) for environment setup
2. Browse the issues labelled [`open-to-contributors`](https://github.com/cassandra/home-information/issues?q=is%3Aissue+is%3Aopen+label%3Aopen-to-contributors)
3. Read the [architecture overview](docs/dev/shared/architecture-overview.md) and [Data Model](docs/dev/shared/data-model.md) documents
4. Start with small improvements to get familiar with the codebase

**Development workflow:**
- Only issues labelled `open-to-contributors` are open to outside contributors; please do not ask to be assigned any other issue. The exception is an issue you filed yourself from your own use of the software: say in it that you'd like to work on it. Comment on the issue you would like to work on and wait to be assigned before starting. This avoids two people working on the same thing, and your comment is what lets the maintainer assign the issue to you. Please work on one assigned issue at a time.
- Fork the repository
- Create feature branches for your changes
- Follow the testing and code quality guidelines  
- Submit pull requests targeting the `staging` branch, using the [pull request template](.github/PULL_REQUEST_TEMPLATE.md) and linking the issue (e.g., `Closes #123`). GitHub fills in the template only when you open the pull request in the web UI; if you use `gh pr create` or another tool, paste it in yourself.
- Describe your manual testing in the template's Manual Testing section: how you ran the change in the app itself, not just the unit tests. A pull request that does not use the template, or does not describe any manual testing, is returned before it is reviewed.
- Leave "Allow edits by maintainers" enabled on your pull request (why? see below)
- Participate in code review discussions

**How pull requests are reviewed:**
- If the approach is sound and only small changes are needed (naming, comments, tidying, small fixes), the maintainer may make them directly and push them to your PR branch, rather than describe them and wait for you to make them. This is more efficient as it saves us a round trip for obvious/trivial things.
- When the changes needed are more substantial, a regular review will be posted (possibly with code annotations).
- Sometimes there may be a combination of the maintainer making small changes, but also requesting larger changes through the review comments.
- When the next step is yours, the maintainer converts the pull request to a draft. Click "Ready for review" when you are done; there is no rush.
- Pull requests are reviewed in the priority order of their issues on the [Roadmap](https://github.com/users/cassandra/projects/1/views/3?visibleFields=%5B%22Title%22%2C168603197%2C168748500%2C%22Assignees%22%2C%22Labels%22%2C%22Status%22%5D), so one for a lower-priority issue may wait a while before it is reviewed.

### Design & User Experience
*Make home technology actually usable and beautiful*

**What we need:**
- User interface improvements and consistency
- User experience research and recommendations
- Visual design and iconography
- Mobile and responsive design improvements
- Accessibility improvements

**Why it matters:** Great home management software needs great design. Most home automation focuses on making things work; we want to make them work well for real people.

**Getting started:**
1. Use the software and document usability issues
2. Create mockups or wireframes for improvements
3. Suggest design patterns that would improve workflows
4. Contribute CSS/HTML improvements

We don't have a formal design workflow yet, but we're eager to work with anyone interested in improving the user experience.

## Project Vision & Goals

Understanding our goals will help you contribute more effectively:

### Core Philosophy
**People-centered home technology.** We believe home technology should adapt to how people think about their homes, not force people to adapt to how engineers organize code.

**Integration over replacement.** Work with existing investments in home automation and security rather than forcing people to start over.

**Local-first, privacy-focused.** Your home information stays in your home, under your control.

### What We're Building
- A spatial, visual interface for home information management
- Integration platform for home automation, security, and monitoring systems  
- A bridge between device-centric automation and information-centric home management

### What Success Looks Like
- Homeowners can find any piece of home information in under 30 seconds
- Setting up new smart devices includes organizing their information, not just connecting them
- Complex homes become easier to manage, not harder

## Getting Help

### Documentation
- **[FAQ](docs/FAQ.md)** - Common questions and answers
- **[Development Guide](docs/Development.md)** - Comprehensive setup and workflow guide
- **[Architecture Overview](docs/dev/shared/architecture-overview.md)** - System design and patterns
- **[Coding Standards](docs/dev/shared/coding-standards.md)** - Code organization and style guide

### Community Support
- **GitHub Issues** - Bug reports, feature requests, and technical questions (please use the issue templates)
- **GitHub Discussions** - General questions and community discussion
- **Pull Request Reviews** - Get feedback on your contributions

### Maintainer Response
We aim to respond to issues and pull requests within a few days. For urgent security issues, see [SECURITY.md](SECURITY.md) for responsible disclosure guidelines.

## Recognition & Community

### Contributor Recognition
- All contributors are listed in release notes
- Significant contributors get recognition in the project documentation
- Maintainer status available for consistent, quality contributors

### Community Standards
We're committed to creating a welcoming, inclusive environment. Please read our [Code of Conduct](CODE_OF_CONDUCT.md) and help us build a positive community around home information management.

### Licensing
By contributing to Home Information, you agree that your contributions will be licensed under the MIT License. See [LICENSE.md](LICENSE.md) for full terms.

## Future Opportunities

As the project grows, we'll need help with:
- **Integration development** - Support for more home automation platforms
- **Mobile applications** - Native iOS and Android apps
- **Cloud services** - Optional cloud sync and backup (while maintaining local-first philosophy)
- **Advanced analytics** - Energy usage patterns, maintenance predictions
- **Community management** - Documentation, tutorials, user support

**Interested in shaping the future of home information management?** We'd love to have you join us. Start with any contribution that matches your interests and skills - every improvement helps make home technology more useful for everyone.

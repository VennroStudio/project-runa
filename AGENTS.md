# Project Runa

- The maintained desktop app is in `outputs/runa`. Its Codex plugin is in `outputs/runa-plugins/plugins/runa`. Earlier prototypes and design studies are reference material.
- Maximize reuse of established components and prefabs. In the Three.js renderer, share factories, geometry, materials and animation helpers where their lifecycle and behavior match. Give each piece of state and each resource a clear owner.
- For every feature, design decision and implementation change, look up current best practices on the internet. Prefer standards, official documentation and primary research. Check the date and applicable versions against the project's runtime. Record the sources that materially influenced the change in the implementation notes or review.
- Reproduce logic bugs before fixing them when possible. For optimization, measure comparable scenarios before and after the change. Preserve established behavior and prefer a clear implementation that covers today's use cases.
- Work in small batches. Run targeted tests after each batch, then run the full suite after integration. Changes to movement, props, animation or voice need coverage through the actual renderer where a mocked test would miss the failure.

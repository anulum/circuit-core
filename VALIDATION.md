<!--
SPDX-License-Identifier: AGPL-3.0-or-later
Commercial license available
© Concepts 1996–2026 Miroslav Šotek. All rights reserved.
© Code 2020–2026 Miroslav Šotek. All rights reserved.
ORCID: 0009-0009-3560-0851
Contact: www.anulum.li | protoscience@anulum.li
CIRCUIT-CORE — repository foundation
-->

# Validation

This checkout's repository foundation is under qualification. Another repository's tests or coverage do not qualify it.

**Qualified here:** the common envelope schema `circuit_core.envelope.v1`, the entity reference schema `circuit_core.entity_reference.v1`, the operation request schema `circuit_core.operation_request.v1`, the admission record schema `circuit_core.admission_record.v1`, the data-handling profile schema `circuit_core.data_handling_profile.v1`, the design view schema `circuit_core.design_view.v1`, the operation profile schema `circuit_core.operation_profile.v1`, the approval record schema `circuit_core.approval_record.v1` the design-loop autonomy envelope schema `circuit_core.design_loop_autonomy_envelope.v1` and the architecture and budget specification schema `circuit_core.system_architecture_and_budget_spec.v1`. A qualified owned schema means its wire bytes are hosted, digest-pinned and pass their golden witnesses; that is structural qualification, not runtime evidence.

**Not qualified here:**

- admission, data-compartment or approval verification;
- enclave isolation or similarity scanning;
- any circuit solver, flow or board.

## Maintained scope

The Python repository controls and their dedicated tests are enrolled in:

- Ruff linting and formatting;
- strict mypy;
- native NumPy-style documentation;
- statement and branch coverage.

**Coverage target:** full meaningful coverage of every maintained source file.

**Test surface:** each repository control exposes a public entry point tested on both success and refusal paths.

## Local and CI entry points

- **Environment:** the selected interpreter and hash-locked dependencies in [Contributing](CONTRIBUTING.md).
- **Named make targets:** inspect their declared local scopes only.
- **Full runs:** full `make ci` and `make preflight` belong in CI or in an admitted pre-push environment.
- **Partial preflight:** records omitted checks as not run and never clears whole-repository acceptance.
- **Public CI:** runs on public material only.

## Evidence limits

- **Approvals.** Key-and-role verification is not hardware proof of human presence.
- **Release scans.** Measured recall on planted excerpts does not exclude human-missed paraphrase.
- **Budgets.** Algebraic budget closure is not physical or electrical sign-off.
- **Workflows.** A static workflow policy check is not hosted execution.

**The maintained repository controls do not establish:**

- domain correctness or physical sign-off;
- a release or DOI;
- hosted acceptance.

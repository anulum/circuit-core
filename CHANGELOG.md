<!--
SPDX-License-Identifier: AGPL-3.0-or-later
Commercial license available
© Concepts 1996–2026 Miroslav Šotek. All rights reserved.
© Code 2020–2026 Miroslav Šotek. All rights reserved.
ORCID: 0009-0009-3560-0851
Contact: www.anulum.li | protoscience@anulum.li
CIRCUIT-CORE — repository foundation
-->

# Changelog

## [Unreleased]

Repository foundation and validation tooling are being prepared. There is no released package, contract-kernel package, admission runner, approval verifier, registered record format or hosted service.

### Added

- The design view wire schema `circuit_core.design_view.v1`: one view of a design in its native form, with its native bytes and format, declared units, the hierarchy of instances and their ports, correspondence maps to other views, its branch and, for a co-design partition view, the partitions with their fixed-point formats (signed two to eight bits, unsigned one to eight, the sign bit counted, and never more fractional bits than bits). A proposed change is a candidate naming its parent, and only an admitted merge, named by its run plan and admission record, makes it mainline; a view is never an envelope successor. Thirty-nine golden cases witness it, and it moves from the planned to the qualified owned schemas. The data-handling profile's description now defines its private and restricted classes and lists the intake refusal of sources whose terms require their return or destruction among its domain rules.

- The data-handling profile wire schema `circuit_core.data_handling_profile.v1`: the declarative policy for a set of artefact classes, each with its visibility, role, compartments and data class (classified exactly as the envelope classifies, which a test holds), whether it may train a model (only training material outside the copyleft quarantine), each holder's external egress ceiling, the external destinations with their kind, contract terms and export classification, and the integration, redistribution and external-transfer reviews, where an absent review blocks the transfer. A public class needs the redistribution review and holds only own or permissive public material, external destinations need the transfer review, and no ceiling or destination admits enclave or quarantined material. The contract terms, the retention, backup and access policy and every review are pinned by their digests. A profile changes only through successor records. Thirty-three golden cases witness it, and it moves from the planned to the qualified owned schemas.

- The admission record wire schema `circuit_core.admission_record.v1`: the decision, admit, refuse or unknown, on one immutable operation request named with its digest, under named policies and profiles and observed preconditions. An admission names no reason and a refusal or an unknown decision names at least one. A physical admission names the effective local authority; a physical refusal or unknown decision names it or records that none existed; any other decision records that it was not a physical command. Its envelope names its own kind and schema id. Twenty-five golden cases witness it, and it moves from the planned to the qualified owned schemas.

- The operation request wire schema `circuit_core.operation_request.v1`: a request to run one allowlisted operation through one provider, with immutable inputs (each with a present digest), the expected state versions, the admission policy and the budget. It embeds the envelope, whose evidence discriminator names the class of the requested operation, and it names no admission result, so a decision is never hashed back into the request; its envelope names its own schema id. Fifteen golden cases witness it, and it moves from the planned to the qualified owned schemas.

- The entity reference wire schema `circuit_core.entity_reference.v1`: a reference to one entity by its authority namespace, opaque stable id, immutable revision or explicit unversioned native identity, typed kind, content digest or explicit absence, and providing authority. It is the field set the envelope holds inline, hosted on its own so that records can embed it; 20 golden cases witness it, and it moves from the planned to the qualified owned schemas. The validator becomes `tools/core_schemas.py`, driven by one table of the hosted schemas and their pinned vendor copies: it validates a record against any hosted schema, refuses an unhosted schema id and a boolean bound, reads at most one byte beyond its bound from a file, and refuses a pinned schema that does not carry its own id.

- The common envelope wire schema `circuit_core.envelope.v1`, which every `circuit_<owner>.<record>.v1` payload embeds: record identity, schema family and version, record kind with its lineage (an original, or a successor naming its predecessor's bytes), the full entity reference of the producer and of the authority or an explicit absence, the creation time with its clock quality, EMT source references each with a retention lease or an explicit absence, the data classification with its compartment rules and the reference of the data-handling profile it was classified under, with that profile's kind and digest (a data-handling profile, which cannot name itself, records that it is one instead), the evidence discriminator (design_only, virtual, built, physical) and namespaced extensions that cannot shadow a core field. `tools/core_schemas.py` validates an envelope's bytes offline against the pinned schema and a pinned copy of the EMT manifest schema, and 42 golden cases witness it. The envelope moves from the planned to the qualified owned schemas; evidence maturity, capabilities and claims are unchanged. referencing becomes a direct development dependency.

### Security

- The development lock moves virtualenv from 21.14.10 to 21.14.13, which fixes PYSEC-2026-4402 (GHSA-cx6f-vjhg-g3cc, CVE-2026-115586): its bash activation script could copy an unescaped `--prompt` value into PS1. virtualenv is a transitive development tool only. The dependency receipt records the new wheel, its metadata and the one dependency edge that selects it, and every pinned digest follows the changed files. No other package moves.

# Morbitype: AI-assisted ICD-11 Clinical Coding

[![ICD-11 MMS](https://img.shields.io/badge/ICD--11_MMS-2026--01-2563eb?style=flat-square)](https://icd.who.int/browse/2026-01/mms/en)
[![Status](https://img.shields.io/badge/status-in_development-d97706?style=flat-square)](src/morbitype/README.md)
[![Python](https://img.shields.io/badge/Python_3.14-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![uv](https://img.shields.io/badge/uv-DE5FE9?style=flat-square&logo=uv&logoColor=white)](https://docs.astral.sh/uv/)
[![Pydantic](https://img.shields.io/badge/Pydantic-E92063?style=flat-square&logo=pydantic&logoColor=white)](https://docs.pydantic.dev/)
[![Ruff](https://img.shields.io/badge/Ruff-D7FF64?style=flat-square&logo=ruff&logoColor=261230)](https://docs.astral.sh/ruff/)
[![pytest](https://img.shields.io/badge/pytest-0A9EDC?style=flat-square&logo=pytest&logoColor=white)](https://pytest.org/)

Morbitype is a clinical coding research project that aims to turn outpatient consultation notes into ranked ICD-11 diagnostic codes. It explores how medical terminology, biomedical language models and classification-aware ranking can help clinicians and coding teams translate free-text documentation into structured health information.

![Morbitype — AI-assisted ICD-11 Clinical Coding](/assets/img/cover.png)

## Why Morbitype?

Clinical notes describe the same condition in different ways: abbreviations, local terminology, symptoms, test results and narrative assessments. Coding requires more than finding a similar disease name; the selected category must reflect the diagnosis and level of specificity supported by the record. Incorrect or inconsistent coding can create downstream rework in reporting, billing and health records.

ICD-11 is designed for digital health systems, with structured definitions and APIs ([WHO, 2026 release](https://www.who.int/news/item/16-02-2026-icd-11-2026-release)). Adoption is phased and varies by country ([WHO implementation guidance](https://www.who.int/standards/classifications/classification-of-diseases/icd-implementation)). Commercial coding automation already serves revenue-cycle teams and outpatient clinics, as illustrated by [Fathom](https://www.fathomhealth.com/index.html) and [CodaMetrix](https://www.codametrix.com/); that establishes an existing product category, not proof of demand for ICD-11 specifically. [Clinical coding research](https://www.nature.com/articles/s41746-023-00768-0) also identifies the difficulty of interpreting complex records and applying evolving coding rules.

The opportunity is to explore an ICD-11-native coding assistant that could fit alongside electronic health records and clinical documentation workflows, with reviewable suggestions rather than autonomous claim submission.

## Approach

The proposed pipeline enriches the ICD-11 catalogue with WHO terminology and classification metadata, compares pretrained biomedical encoders and lexical retrieval, and ranks candidate codes using clinical context and coding specificity. Evaluation focuses on exact top-1/top-3 accuracy and generalization across note styles, languages and diagnostic chapters.

```mermaid
flowchart LR
    WHO["WHO ICD-11"] --> KB[("Enriched catalogue")]
    KB --> RET["Candidate retrieval"]
    NOTE["Clinical note"] --> RET
    RET --> RANK["Clinical code ranking"]
    NOTE --> RANK
    RANK --> OUT["Ranked ICD-11 codes"]
    OUT --> REVIEW["Human review"]
```

The current implementation is at the scaffold stage. The diagram describes the intended workflow, not a deployed or clinically validated system.

## Setup

You need Python 3.14, [uv](https://docs.astral.sh/uv/) and Git.

```bash
git clone https://github.com/KayvanShah1/morbitype.git
cd morbitype
uv sync
```

Copy [`.env.example`](.env.example) to `.env` when configuring external services. On Windows PowerShell use `Copy-Item .env.example .env`; on Unix use `cp .env.example .env`.

```dotenv
# WHO ICD API (for planned data enrichment)
WHO_ICD_API__CLIENT_ID=
WHO_ICD_API__CLIENT_SECRET=

# Logging
LOGGING__LEVEL=INFO
LOGGING__FILE_ENABLED=false
```

WHO credentials can be obtained from the [ICD API portal](https://icd.who.int/icdapi). Optional model-provider credentials are documented in the environment template. No API keys are required to initialize the scaffold.

Run scaffold checks with `uv run pytest`. See the [package README](src/morbitype/README.md) for module responsibilities, data layout and development workflow.

#### Disclaimer

<sub>Morbitype is an experimental research and engineering project, not a medical device or a production coding, diagnostic, or billing service. Its outputs are not clinically validated and require review by qualified professionals before use in clinical records or claims. ICD-11 is maintained by the World Health Organization; this project is not affiliated with or endorsed by WHO. Source terminology remains subject to its applicable licensing terms.</sub>

# Security

medparse runs locally and does not phone home. The risks that matter are data you hand it, and dependencies you choose to install.

## Supported use

- Process documents on a machine you control.
- Keep the default rules extractor when the document might be sensitive. The Streamlit demo does this.
- Treat LLM base URLs as a data export. The document text is sent there.

## Reporting

Open a private report to the maintainer, Rakesh Ramakrishna Pai, through the repository's security advisory flow once the project is hosted on GitHub. Until then, contact the maintainer directly and do not file a public issue that includes exploit detail.

Do not include real patient data in a report. A synthetic file from `medparse generate` is enough to reproduce a parser bug.

## What is out of scope

medparse does not de-identify documents. A finding that "the tool stored the name that was printed on the page" is expected behavior, not a vulnerability. Findings about clinical accuracy belong in a normal issue, with the synthetic input attached.

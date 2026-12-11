# Phase 3B scorer limitations

The separate eight-question set uses three synthetic, single-chunk SOPs. Five questions exercise
the search endpoint, two exercise AI Manager with live SQL plus document retrieval, and one
checks abstention. These measurements do not estimate performance on larger corpora, scanned
pages, conflicting policies, complex tables or unseen restaurant terminology.

Retrieval accuracy uses the first citation on the seven answerable questions. Citation correctness
checks document identity, filename, section, ordinal and verbatim source passage. Groundedness
checks the emitted evidence against corpus text and tenant-scoped SQL counts. A faithfully quoted
irrelevant passage can pass both checks. Seven of 13 returned passages matched the designated
target document. The scorer does not independently verify the truth of an uploaded policy.

Use rag_results_scoped.json for reported metrics. The first evaluation artifact, rag_results.json,
used an unscoped SQL oracle, which incorrectly marked both hybrid answers wrong. The rerun uses
the same restaurant setting as the authenticated endpoint. The original 60-question scorer and
its saved runs were untouched.

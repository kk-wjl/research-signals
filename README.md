# Research collaborator discovery pilot

Given a research intent, rank authors by the papers that support the match.
The experiment compares BM25, a pretrained MiniLM encoder, and a hybrid
with evidence reranking on the same fixed OpenAlex corpus.
Runs locally on CPU without a hosted inference account or model training.

## Run from this directory

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
mkdir -p model
base=https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main
curl -fLsS "$base/tokenizer.json" -o model/tokenizer.json
curl -fLsS "$base/onnx/model.onnx" -o model/model.onnx
.venv/bin/python compare.py
.venv/bin/python evaluate.py
```

The included `data/openalex.json` is the frozen snapshot. To fetch a new
snapshot, run `.venv/bin/python fetch.py --output data/openalex-new.json`.
The script optionally reads `OPENALEX_API_KEY` from the environment.
A new snapshot can produce different top-five evidence and will need new
judgments. Corpus and model checksums are in the comparison report.

## Data and ranking

- [OpenAlex](https://help.openalex.org/api/) works were retrieved with four
  robotics searches for publications dated 2018 through November 27, 2026,
  then deduplicated by work ID. The corpus is a targeted slice.
- Both methods input paper titles and available abstracts. BM25 uses
  term frequency and inverse document frequency. MiniLM uses up to 256
  tokens per text, masked mean pooling, and cosine similarity.
  [Model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
- An author gets the best paper score plus 0.1 times each of the next two
  positive scores. At most two recommendations per list can share the same
  strongest evidence paper. Coauthors receive the same paper score. The
  ranking does not give evidence of each author's individual contribution.

## Hybrid reranking

The hybrid takes the top 25 papers from each retriever and merges them by
OpenAlex work ID. Reciprocal rank fusion adds `1 / (60 + rank)` for each
list that found a paper. The reranker then uses title and abstract cues
to prioritize papers that appear to provide direct original research,
other or unconfirmed work, reviews, and conference reports, in that order.
The relevance cues are configured in `fusion.py` for the three pilot intents.
Neither the fusion step nor the rules read the evaluation labels. Author
aggregation uses the same scoring formula, with supporting papers from
the lead evidence tier, and the same two-author limit per lead paper.

## Evaluation

The assistant reviewed the union of top-five lead papers across the three
methods after seeing the outputs and kept all existing judgments unchanged. Grade 2 is direct primary evidence for the query.
Grade 1 is adjacent work or a topical review. Grade 0 is unhelpful evidence.
Strict Precision@5 counts grade-2 cards. Pooled nDCG@5 accounts for ordering.
The same query and paper always receive the same grade. Coauthors can share
a grade because the judgment covers the evidence on the card.

Three pilot queries provide a diagnostic on lead evidence only. They also
informed the reranking rules, so this is a development comparison. There is
no independent or blind annotation, generalization estimate, or evidence of
willingness to collaborate. To evaluate a later version, recruit users to
write their own queries, shuffle the pooled cards without model labels,
and use their judgments on held-out queries.

See [results](artifacts/RESULTS.md), [rankings](artifacts/comparison.json),
[labels](data/pilot_labels.json), and [evaluation](artifacts/evaluation.json).

## Find people to meet

```sh
.venv/bin/python serve.py
```

Start the local model below and open <http://127.0.0.1:8770/>. Describe who
you want to meet and what you want to learn, or choose an example.
Search defaults to all disciplines. Optional cascading filters expose the four
[OpenAlex taxonomy levels](https://help.openalex.org/data/topics/) (4 domains,
26 fields, 252 subfields and 4,516 topics in the bundled catalog). The most
specific selection matches any assigned topic on a work. Work type and
publication date filters can be combined with the taxonomy. Run
`.venv/bin/python taxonomy.py` to refresh the bundled labels and work types.
**Region** filters by the continent of the individual author's affiliation on their
matched work. **Research activity** filters the publication date of matched
works, including an optional five-year window. **Academic role** checks public
ORCID records when selected. For PhD searches it also looks up the authors'
education institutions in OpenAlex and follows public links and sitemaps from
their official homepages. It checks a bounded set of pages on up to six campuses
per search and uses department names in publication affiliations to guide page
selection. The maintainer-registered rosters in `academic_directories.py`
provide extra coverage, including some lab sites hosted outside a campus domain.
The author's name and OpenAlex institution must agree with the site, and the
page must explicitly indicate current doctoral status. Authors without ORCID
can qualify. Each role match links to its evidence. Coverage depends on the
institution's public site structure and availability.

The local model extracts focused research phrases from the current input.
The app searches [OpenAlex works](https://help.openalex.org/data/works/) live,
deduplicates candidates, combines BM25 and exact MiniLM rankings, and groups
works by OpenAlex author ID. Results show five researchers at a time, up to 25
per search. **Not a fit? Try another 5** shows the next group, including
any smaller final group. The hosted site can defer part of the diversity
ranking until that first click. **Previous 5** revisits earlier matches
without running another search. Each card links to a lead work with
a supporting excerpt, work type, publication date, and source venue. An
ORCID link appears when available.
Publication affiliations reflect the evidence paper and may differ from a current role.

**Rate this search** accepts one to five stars and an optional comment. Each
submission creates a `search_feedback` event in the service log with a feedback
ID, rating, comment and UTC time. On Render, filter the service logs for that
event name. The workspace's [log retention period](https://render.com/docs/logging#retention-period) applies.

School research adds up to 8% to the author relevance score using the share of
OpenAlex works in the top citation decile within the search subfield. The
optional **Your education experience** accepts bachelor's, master's, and PhD
school names. An independently supported shared institution adds 18% once per
person. Cards link to the evidence used.

When **PhD student** is selected, the search also queries topic-matched papers
within the schools you entered that match the region filter. It joins the
verified doctoral matches with the initial candidates before ranking them.
Results added through these school searches link to their paper and role evidence.
For the general PhD search, half of the ORCID checks follow the initial author
ranking. The remaining checks give preference to papers that have fewer than
two authors in the verification shortlist.

The general ranking prioritizes relevance and reduces repeated institutions
and overlapping lead papers. **Why this match?** breaks the planned topic into
research criteria and checks them against the matching paper's title and
abstract. Direct evidence ranks ahead of related matches within each school
group. MiniLM can help identify related excerpts. Direct support requires
explicit text from the paper. The panel links its source and flags gaps when
the available text cannot confirm a criterion.

With education preferences, the search aims for
three people from the entered schools and two from elsewhere in one group,
then two and three in the next. The entered schools share the same allocation.
When the PhD pool is short on people from other schools, a deeper topic search
can add authors with public role evidence within the current filters.
It also checks for candidates at entered schools that have no verified match
from the initial school search.

Live search needs an internet connection. Set `OPENALEX_API_KEY` on the
server if anonymous usage is insufficient. Repeated searches can use a
short-lived cache. OpenAlex receives the generated research search phrases.
The full goal and generative model stay local.

Include your project and research interests in the topic search. Click an
author's name in the results to expand the profile for that OpenAlex author ID.
The profile uses the submitted search description for the research overlap and
conversation question. It loads recent papers and looks for an author homepage
via public ORCID links and arXiv project pages. Advisor and collaborator labels
require explicit homepage evidence. Paper coauthors link to their shared work.

### Optional robotics index experiment

To reproduce the earlier local index experiment, build its paper library and
explicitly enable the backend. It applies to unfiltered tactile robotics goals.

```sh
.venv/bin/python robotics_vectors.py --pages 7
.venv/bin/python serve.py --robotics-backend hnsw
```

The builder uses bounded tactile and robot manipulation searches, including
separate slip detection and regrasp searches. It filters to six calendar months,
deduplicates by work ID and DOI, saves float32 MiniLM vectors and a Faiss HNSW
index together, and reuses matching embeddings when refreshed. The app reads
precomputed paper vectors and applies the current six-month date window again
on every new search. It searches BM25 and MiniLM, fuses their paper ranks, and
prefers task evidence over reviews. The author cards link to distinct lead
papers when enough are available. The API reports the index refresh date,
eligible work count and chosen vector backend. Run the build again
to pull newer publications. If there is no matching index or its date range is
empty, the app retrieves a small live OpenAlex candidate set and uses exact cosine.
Coauthorship does not verify a person's individual contribution or current role.

Start with `--robotics-backend exact` to use full-scan NumPy on the same vectors.
To compare search latency and Recall@25 on the stored library, run:

```sh
VECLIB_MAXIMUM_THREADS=1 .venv/bin/python benchmark_robotics_index.py --as-of 2026-11-28
```

The [local index comparison](artifacts/ROBOTICS_INDEX_RESULTS.md) records latency,
Recall@25, and the five people shown by each backend on the annotated queries.
Run the earlier three-method comparison on new live OpenAlex results with
`.venv/bin/python benchmark_recent_robotics.py --as-of 2026-11-28`.
The [recent results](artifacts/RECENT_ROBOTICS_RESULTS.md) list the recorded
run's top five per method and the evidence judgments used for Precision@5.

## Run the local search planner

On Apple Silicon, run the local language model in a second terminal from this
directory. The first run downloads about 2.3 GB of model weights.

```sh
UV_CACHE_DIR="$PWD/model/uv-cache" uv venv --python 3.12 .venv-rag
UV_CACHE_DIR="$PWD/model/uv-cache" uv pip install --python .venv-rag/bin/python mlx-lm==0.32.2
HF_HOME="$PWD/model/huggingface" .venv-rag/bin/mlx_lm.server \
  --host 127.0.0.1 --port 8771 --model mlx-community/Qwen3-4B-Instruct-2507-4bit
```

Keep `.venv/bin/python serve.py` running on port 8770. The local model turns the
goal into search phrases. Match explanations come from the same title and
abstract evidence used in ranking.

## Deploy on Render

Connect this repository in a [Render Blueprint](https://render.com/docs/blueprint-spec)
to create the Free web service in the included configuration. The build downloads
a pinned quantized MiniLM model. The hosted demo searches live OpenAlex, runs
BM25 and MiniLM ranking on CPU, and uses keyword-based query planning.

The research phrases reach OpenAlex. The hosted demo can start with anonymous
OpenAlex access and accepts an optional server-side `OPENALEX_API_KEY` for more
capacity. The health check is `/health`. A free instance can take about a minute
to wake after a period of inactivity.

### Concurrent visitors

Each hosted process runs up to two research jobs and holds four more in FIFO
order for up to 65 seconds before they start. Searches and profile lookups
share these slots. Up to eight additional callers can join identical pending
jobs, including the same filters, project context and cache window. Each
search response gets a separate feedback ID. Static pages, health checks and
feedback bypass the queue.

The browser retries a busy response once after the server's suggested delay
plus jitter. Provider quota errors do not trigger this retry. Network I/O
overlaps while hosted ONNX inference is serialized to limit peak memory.
Inspect the HTTP `Server-Timing` header for queue and compute time (including
external lookups), or shared wait time, in milliseconds. The limits apply
per process and do not guarantee latency for slow upstream requests.

Run `python -m unittest -v test_search_queue` with Python 3.12 to exercise
the local HTTP server using controlled lookups without spending API quota.

### First-page latency

The hosted UI requests `first_page: true` with the same 25-result limit.
Candidate retrieval, lead-author checks, evidence and school scoring stay
intact. The diversity ranker looks ahead four places, so the first five
choices depend on at most the first eight candidates and the query. Preserve
whole MiniLM batches including the query batch because dynamic quantization
is sensitive to batch composition. Only identical ordered batches can reuse
cached vectors. School balancing needs the full pool and uses eager ranking.

When the response includes a continuation, POST it as `{"continuation":"…"}`
to `/api/research/more` for the completed list. The token is valid for up to
15 minutes within the same process, subject to eviction after 64 entries.
HTTP 410 means the client needs a fresh search. Clients that omit
`first_page` still receive all results in one call.

In `Server-Timing`, `encoder` and `encoder_wait` are nested within retrieval,
evidence and diversity. Do not add them to the stage durations. Run
`python -m unittest -v test_search_queue test_progressive` for queue,
cache and page-order checks.

"use strict";

const find = id => document.getElementById(id);
const BATCH_SIZE = 5;
const RECOMMENDATION_LIMIT = 25;
const SEARCH_STORAGE_KEY = "research-signals:search";
const EDUCATION_LABELS = {bachelor: "Bachelor’s", master: "Master’s", phd: "PhD"};
const AUTHOR_LABELS = {first: "First author", co_first: "Co-first author", coauthor: "Co-author", author: "Author"};
const countryNames = new Intl.DisplayNames(["en"], {type: "region"});

function make(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function externalLink(text, href, className) {
  const link = make("a", text, className);
  link.href = href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function renderResearchAnswer(output, data) {
  const claims = data.claims.map(claim => {
    const paragraph = make("p", claim.text + " ");
    const cite = externalLink("[" + claim.paper.id + "]", claim.paper.url, "qa-citation");
    cite.setAttribute("aria-label", "Source " + claim.paper.id + ", " + claim.paper.title);
    paragraph.append(cite);
    return paragraph;
  });
  output.replaceChildren(...claims);
  if (data.message) output.append(make("p", data.message));
  if (!claims.length) return;

  const evidence = make("details", undefined, "qa-evidence");
  evidence.append(make("summary", "View cited evidence"));
  const shown = new Set();
  for (const {paper, quote} of data.claims) {
    const key = paper.id + "\n" + quote;
    if (shown.has(key)) continue;
    shown.add(key);
    const title = "[" + paper.id + "] " + paper.title + (paper.year ? " (" + paper.year + ")" : "");
    evidence.append(externalLink(title, paper.url, "paper"), make("blockquote", quote));
  }
  output.append(evidence);
}

function researcherQuestions(author, topic, workIds) {
  const panel = make("details", undefined, "research-qa");
  const summary = make("summary", "Why this researcher?");
  summary.setAttribute("aria-label", "Why this researcher? " + author.name);
  const form = make("form", undefined, "qa-form");
  const field = make("label", "Ask about " + author.name);
  const question = make("input");
  question.type = "text";
  question.required = true;
  question.minLength = 8;
  question.maxLength = 400;
  question.placeholder = "e.g. What did their research test?";
  field.append(question);
  const submit = make("button", "Ask", "search-submit");
  submit.type = "submit";
  form.append(field, submit);

  const status = make("p", "", "search-status");
  status.setAttribute("role", "status");
  const output = make("div", undefined, "qa-answer");
  panel.append(summary, form, status, output);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    status.classList.remove("notice");
    output.replaceChildren();
    status.textContent = "Checking the researcher’s publications…";
    try {
      const response = await fetch("/api/research/ask", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({author: author.profile_url.split("/").pop(), topic, question: question.value.trim(), work_ids: workIds})
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Could not answer the question.");
      renderResearchAnswer(output, data);
      const count = data.papers_checked;
      status.textContent = count + (count === 1 ? " publication checked" : " publications checked");
    } catch (error) {
      status.classList.add("notice");
      status.textContent = error instanceof Error && !(error instanceof SyntaxError || error instanceof TypeError)
        ? error.message : "Could not reach the answer service. Try again shortly.";
    } finally {
      submit.disabled = false;
    }
  });
  return panel;
}

function paperMetadata(paper, date) {
  const fields = [AUTHOR_LABELS[paper.author_role], paper.type && workTypeLabel(paper.type), paper.venue, date].filter(Boolean);
  if (!fields.length) return null;
  const meta = make("p", fields.join(" · "), "work-meta");
  if (paper.author_role_source) {
    meta.append(" · ", externalLink("Equal-contribution statement", paper.author_role_source));
  }
  return meta;
}

function evidenceSection(label, content, source) {
  const section = make("div");
  const detail = make("dd");
  if (content) detail.append(content);
  if (source) {
    detail.append(externalLink(source.title, source.url, "discovery-source"));
    const metadata = paperMetadata(source, source.date ? publicationDate.format(new Date(source.date)) : source.year);
    if (metadata) detail.append(metadata);
    if (source.work_topic) detail.append(make("p", "OpenAlex topic · " + source.work_topic, "work-meta"));
  }
  section.append(make("dt", label), detail);
  return section;
}

const publicationDate = new Intl.DateTimeFormat("en", {dateStyle: "medium", timeZone: "UTC"});

function officialEvidence(sources) {
  const list = make("ul", undefined, "official-evidence");
  for (const source of sources) {
    const item = make("li");
    const kind = [source.type, source.label];
    if (source.date) kind.push(publicationDate.format(new Date(source.date)));
    item.append(
      make("p", kind.join(" · "), "source-kind"),
      make("p", source.excerpt),
      externalLink(source.title, source.url, "discovery-source")
    );
    list.append(item);
  }
  return list;
}

function renderLiveResults(search, showWeb) {
  const {data} = search;
  const people = showWeb ? data.web.people : data.people;
  search.showWeb = showWeb;
  const start = search.batch * BATCH_SIZE;
  const baseline = new Set(data.people.map(author => author.id));
  const period = data.publication_window;
  const rows = people.slice(start, start + BATCH_SIZE).map((author, index) => {
    const item = make("li", undefined, "rank");
    const number = make("span", String(index + 1), "rank-number");
    number.setAttribute("aria-hidden", "true");
    const details = make("div");
    const heading = make("div", undefined, "person-line");
    const profile = /^A\d{1,16}$/.test(author.id) && !author.website_only
      ? expandableProfile(author, search)
      : null;
    heading.append(profile?.button || externalLink(author.name, author.profile_url, "person-name"));
    if (author.orcid_url) heading.append(externalLink("ORCID", author.orcid_url, "person-affiliation"));
    if (showWeb && !baseline.has(author.id)) heading.append(make("span", "Added with websites", "grade"));
    details.append(heading);
    const country = author.affiliation_country && countryNames.of(author.affiliation_country);
    const affiliation = [author.affiliation_on_lead_work, country].filter(Boolean);
    if (affiliation.length) {
      details.append(make("div", affiliation.join(", ") + " · affiliation on work", "person-affiliation"));
    }
    if (author.role_evidence) {
      const {title, organization, source, url, start_date: start} = author.role_evidence;
      const historical = Boolean(author.past_schools?.length);
      const role = make("div", [title, organization, historical && start && "Since " + start.slice(0, 4)]
        .filter(Boolean).join(" · "), "person-affiliation");
      if (historical || source !== "University website") {
        role.append(" · ", externalLink(historical ? "Current role evidence" : source || "ORCID role evidence", url));
      }
      details.append(role);
    }
    if (author.school_search?.length) {
      details.append(make("div", "Found by school search · " + author.school_search.join(", "), "person-affiliation"));
    }
    const pastSchools = author.past_schools || [];
    for (const {school, sources} of pastSchools) {
      const earlier = make("div", "Earlier affiliation · " + school, "person-affiliation");
      for (const {title, url, detail, period} of sources) {
        const evidence = [detail, period].filter(Boolean).join(", ");
        if (evidence) earlier.append(" · ", evidence);
        earlier.append(" · ", externalLink(title, url));
      }
      details.append(earlier);
    }
    for (const {school, sources} of author.shared_schools || []) {
      if (pastSchools.some(match => match.school === school)) continue;
      const match = make("div", undefined, "person-affiliation");
      match.append("Shared school · " + school);
      for (const source of sources) {
        if (source.title !== "University website") match.append(" · ", externalLink(source.title, source.url));
      }
      details.append(match);
    }
    if (author.school_research) {
      const signal = author.school_research;
      const share = Math.round(100 * signal.top_cited / signal.works);
      const research = make("div", undefined, "person-affiliation");
      research.append("School research · ", externalLink(signal.school + " in " + signal.subfield, signal.url),
        ` · ${share}% in the top citation decile since ${signal.start}`);
      details.append(research);
    }
    const evidence = make("dl", undefined, "discovery-evidence");
    const match = author.fit.paper;
    const lead = match?.author_role === "first" || match?.author_role === "co_first";
    const matchLabel = lead ? "Lead-authored match" : match?.author_role ? "Related publication" : "Evidence for this match";
    evidence.append(evidenceSection(matchLabel, author.fit.text && make("p", author.fit.text), match));
    if (author.papers?.[1]) evidence.append(evidenceSection("Supporting publication", null, author.papers[1]));
    if (showWeb && author.web_sources?.length) {
      const supplementary = author.website_only ? author.web_sources.slice(1) : author.web_sources;
      evidence.append(evidenceSection("What official sites add", officialEvidence(supplementary)));
    }
    if (!profile) {
      const openerSource = author.opener.paper?.url === author.fit.paper?.url ? undefined : author.opener.paper;
      evidence.append(evidenceSection("What to ask", make("p", author.opener.text), openerSource));
    }
    details.append(evidence);
    if (profile) details.append(profile.panel);
    else if (!author.website_only) details.append(researcherQuestions(author, data.topic, author.papers?.map(paper => paper.work_id)));
    item.append(number, details);
    return item;
  });
  find("live-rankings").replaceChildren(...rows);
  const remaining = people.length - start - rows.length;
  find("recommendation-actions").hidden = !rows.length;
  find("replace-people").disabled = remaining < BATCH_SIZE;
  find("batch-status").textContent = rows.length && remaining < BATCH_SIZE
    ? "There aren’t five more matches for another batch."
    : "";
  const webMatches = data.web?.people.length || 0;
  find("source-comparison").hidden = webMatches === 0;
  find("use-websites").setAttribute("aria-pressed", String(showWeb));
  find("publications-only").setAttribute("aria-pressed", String(!showWeb));
  const baselineSource = find("baseline-source");
  const applied = [data.scope, data.place, data.role, data.lead_only && "First or co-first authors",
    data.work_type && workTypeLabel(data.work_type),
    period && (period.start <= period.end ? "Publications " + period.start + " through " + period.end
      : "Publications from " + period.start)].filter(Boolean);
  baselineSource.hidden = applied.length === 0;
  baselineSource.textContent = applied.join(" · ");
  const retrieval = data.retrieval;
  const source = retrieval?.indexed_at
    ? "Local OpenAlex index · refreshed " + retrieval.indexed_at.slice(0, 10)
    : "Live OpenAlex";
  const backend = retrieval?.backend === "hnsw" ? "Faiss HNSW" : "exact CPU KNN";
  find("discovery-queries").textContent = source + " · " + data.papers_checked
    + " works checked · BM25 + MiniLM (" + backend + ") · Topic, institution, and paper re-ranking · "
    + data.queries.join(" · ");
  find("live-results").hidden = false;
  const webCoverage = find("website-coverage");
  const checks = data.role_checks;
  const coverage = [];
  if (data.web?.pages_checked) coverage.push(data.web.pages_checked + " official pages checked");
  if (checks) {
    if (checks.authors !== undefined) {
      coverage.push(checks.authors + " authors identified · " + checks.linked_orcid + " with linked ORCID");
    }
    coverage.push(checks.checked + " ORCID profiles checked for role evidence");
    if (checks.unavailable) coverage.push(checks.unavailable + " profiles could not be fully checked");
    if (checks.directory_pages_checked || checks.directory_pages_unavailable) {
      coverage.push(checks.directory_pages_checked + " registered directories checked");
      if (checks.directory_pages_unavailable) {
        coverage.push(checks.directory_pages_unavailable + " directories unavailable");
      }
    }
    if (checks.auto_pages_checked) {
      coverage.push(checks.auto_pages_checked + " public pages across " + checks.auto_schools_checked
        + " university sites searched automatically");
    }
    if (checks.auto_sites_unavailable) coverage.push("University site discovery temporarily unavailable");
    if (checks.verified !== undefined) coverage.push(checks.verified + " distinct doctoral matches verified");
  }
  const schoolRecall = data.school_recall;
  if (schoolRecall?.schools.length) {
    coverage.push(schoolRecall.schools.join(", ") + " · " + schoolRecall.papers_checked + " works checked · "
      + schoolRecall.added + " additional PhD matches");
    if (schoolRecall.unavailable_queries) coverage.push("Some school queries were unavailable");
    if (schoolRecall.official_sites_unavailable) coverage.push("School website discovery temporarily unavailable");
  }
  if (data.wider_recall) {
    const wider = data.wider_recall;
    coverage.push(wider.papers_checked + " works checked in broader search · "
      + wider.added + " additional PhD matches");
    if (wider.unavailable_queries) coverage.push("Some broader queries were unavailable");
  }
  if (data.historical_recall) {
    const alumni = data.historical_recall;
    coverage.push("History at " + alumni.schools.join(", ") + " · " + alumni.cohort + " school-history records"
      + " · " + alumni.recent_papers + " relevant papers · " + alumni.historical_matches
      + " earlier affiliations confirmed · " + alumni.added + " additional matches");
    if (alumni.unavailable_queries) coverage.push("Some history queries were unavailable");
  }
  webCoverage.textContent = coverage.join(" · ");
  webCoverage.hidden = !coverage.length;
  find("search-status").textContent = rows.length
    ? rows.length + (rows.length === 1 ? " recommendation" : " recommendations")
    : data.lead_only && data.papers_checked ? "No first- or co-first-author matches for these filters."
      : data.role && data.papers_checked ? "No candidates with matching public role evidence. Try Any role for more results."
      : "No matching works found. Try broadening the terms or filters.";
}

function workTypeLabel(value) {
  return value.charAt(0).toUpperCase() + value.slice(1).replaceAll("-", " ");
}

function fillSelect(select, options, previous = select.value) {
  select.replaceChildren(select.options[0], ...options.map(row => new Option(row.name, row.id)));
  select.value = options.some(row => row.id === previous) ? previous : "";
}

function readSearch() {
  try {
    return JSON.parse(sessionStorage.getItem(SEARCH_STORAGE_KEY));
  } catch {
    return null;
  }
}

function rememberSearch(search) {
  try {
    sessionStorage.setItem(SEARCH_STORAGE_KEY, JSON.stringify(search));
  } catch {
    // The current form and results are available even with browser storage disabled.
  }
}

function initSearchPage(form) {
  const searchSection = document.querySelector(".research-search");
  if ("IntersectionObserver" in window && searchSection.getBoundingClientRect().top >= window.innerHeight) {
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      searchSection.classList.remove("reveal-pending");
      observer.disconnect();
    }, {rootMargin: "0px 0px -20px"});
    searchSection.classList.add("reveal-pending");
    observer.observe(searchSection);
  }

  const goalInput = find("research-goal");
  const domain = find("discipline-domain");
  const field = find("discipline-field");
  const subfield = find("discipline-subfield");
  const topicInput = find("discipline-topic");
  const topicOptions = find("topic-options");
  const workType = find("work-type");
  const period = find("publication-period");
  const region = find("research-region");
  const academicRole = find("research-role");
  const educationFields = Object.keys(EDUCATION_LABELS).map(level => [level, find(level + "-school")]);
  const saved = readSearch();
  let taxonomy;
  let topicsByLabel = new Map();

  function restoreSearch({request, selection}) {
    goalInput.value = request.goal;
    goalInput.setCustomValidity("");
    period.value = request.period;
    academicRole.value = request.role;
    for (const [level, input] of educationFields) input.value = request.education[level];
    if (taxonomy) {
      domain.value = selection.domain;
      workType.value = request.work_type;
      region.value = request.place;
      refreshTaxonomy(selection);
    }
  }
  if (saved?.request) restoreSearch(saved);
  const showSearch = initResultsSection(restoreSearch);

  function refreshTaxonomy(selection = {}) {
    fillSelect(field, taxonomy.fields.filter(row => !domain.value || row.domain === domain.value), selection.field);
    const inField = row => (!domain.value || row.domain === domain.value) && (!field.value || row.field === field.value);
    fillSelect(subfield, taxonomy.subfields.filter(inField), selection.subfield);
    const topics = taxonomy.topics.filter(row => inField(row) && (!subfield.value || row.subfield === subfield.value));
    const counts = new Map();
    for (const topic of topics) counts.set(topic.name, (counts.get(topic.name) || 0) + 1);
    topicsByLabel = new Map(topics.map(row => [counts.get(row.name) > 1 ? row.name + " (" + row.id + ")" : row.name, row.id]));
    topicOptions.replaceChildren(...[...topicsByLabel.keys()].map(label => new Option(label, label)));
    const topic = selection.topic ?? topicInput.value;
    topicInput.value = topicsByLabel.has(topic) ? topic : "";
    topicInput.setCustomValidity("");
  }

  async function loadTaxonomy() {
    try {
      const response = await fetch("taxonomy.json");
      if (!response.ok) throw new Error("Taxonomy unavailable");
      taxonomy = await response.json();
      fillSelect(domain, taxonomy.domains, saved?.selection.domain);
      fillSelect(workType, taxonomy.work_types.map(id => ({id, name: workTypeLabel(id)})), saved?.request.work_type);
      fillSelect(region, taxonomy.regions.map(row => ({...row, id: "region:" + row.id})), saved?.request.place);
      refreshTaxonomy(saved?.selection);
      find("taxonomy-status").textContent = taxonomy.domains.length + " domains · " + taxonomy.fields.length
        + " fields · " + taxonomy.subfields.length + " subfields · " + taxonomy.topics.length.toLocaleString("en") + " topics";
    } catch {
      find("taxonomy-status").textContent = "Taxonomy unavailable. Search across all disciplines instead.";
    }
  }
  loadTaxonomy();

  for (const select of [domain, field, subfield]) {
    select.addEventListener("change", () => { if (taxonomy) refreshTaxonomy(); });
  }
  goalInput.addEventListener("input", () => goalInput.setCustomValidity(""));
  topicInput.addEventListener("input", () => topicInput.setCustomValidity(""));

  form.addEventListener("submit", event => {
    event.preventDefault();
    const goal = goalInput.value.trim();
    if (goal.length < goalInput.minLength) {
      goalInput.setCustomValidity("Describe who you want to meet in at least 8 characters.");
      goalInput.reportValidity();
      return;
    }
    const topic = topicInput.value.trim();
    const topicId = topicsByLabel.get(topic);
    if (topic && !topicId) {
      topicInput.setCustomValidity("Choose an OpenAlex topic from the suggestions or clear the topic field.");
      topicInput.reportValidity();
      return;
    }
    const scope = topicId ? "topic:" + topicId : subfield.value ? "subfield:" + subfield.value
      : field.value ? "field:" + field.value : domain.value ? "domain:" + domain.value : "";
    const selectedTopic = taxonomy?.topics.find(row => row.id === topicId);
    const parent = taxonomy?.subfields.find(row => row.id === selectedTopic?.subfield);
    showSearch({
      request: {goal, scope, work_type: workType.value, period: period.value, place: region.value, role: academicRole.value,
        education: Object.fromEntries(educationFields.map(([level, input]) => [level, input.value.trim()])),
        limit: RECOMMENDATION_LIMIT},
      selection: {domain: domain.value, field: field.value, subfield: subfield.value, topic},
      broader: parent && {name: parent.name, selection: {domain: selectedTopic.domain, field: selectedTopic.field,
        subfield: parent.id, topic: ""}}
    });
  });

  for (const example of form.querySelectorAll(".research-examples button")) {
    example.addEventListener("click", () => {
      goalInput.value = example.dataset.goal;
      goalInput.setCustomValidity("");
      for (const control of [domain, field, subfield, topicInput, workType, region, academicRole]) control.value = "";
      period.value = "all";
      if (taxonomy) refreshTaxonomy();
      form.requestSubmit();
    });
  }

  if (window.location.hash === "#results-view") {
    if (saved?.request?.goal) showSearch(saved);
    else window.location.replace("#research-view");
  }
}

function showEducationMatches(education) {
  if (!education) return;
  const matching = education.matched.map(({level, school}) => EDUCATION_LABELS[level] + " · " + school).join(" / ");
  const unclear = education.unresolved.map(({name}) => "“" + name + "”").join(", ");
  const advice = unclear ? "Could not identify " + unclear + ". Try the full university name and city." : "";
  find("education-status").textContent = [matching, advice].filter(Boolean).join(". ");
}

function initResultsSection(restoreSearch) {
  const section = find("results-view");
  const status = find("search-status");
  const summary = find("submitted-goal");
  const spinner = find("search-spinner");
  const retry = find("retry-search");
  let currentSearch;
  let activeRequest;
  let lastDiscovery;

  function scrollToResults() {
    if (window.location.hash !== "#results-view") history.pushState(null, "", "#results-view");
    section.focus({preventScroll: true});
    section.scrollIntoView({block: "start"});
  }

  function changeResultSources(showWeb) {
    if (!lastDiscovery || lastDiscovery.showWeb === showWeb) return;
    lastDiscovery.batch = 0;
    renderLiveResults(lastDiscovery, showWeb);
  }
  find("use-websites").addEventListener("click", () => changeResultSources(true));
  find("publications-only").addEventListener("click", () => changeResultSources(false));
  const replace = find("replace-people");
  replace.addEventListener("click", () => {
    if (!lastDiscovery || replace.disabled) return;
    lastDiscovery.batch += 1;
    renderLiveResults(lastDiscovery, lastDiscovery.showWeb);
    scrollToResults();
  });

  async function runSearch(search) {
    activeRequest?.abort();
    const controller = new AbortController();
    activeRequest = controller;
    currentSearch = search;
    const {request, selection, broader} = search;
    rememberSearch(search);
    lastDiscovery = null;
    retry.hidden = true;
    find("live-results").hidden = true;
    find("education-status").textContent = "";
    summary.textContent = request.goal;
    section.hidden = false;
    scrollToResults();
    spinner.hidden = false;
    status.classList.remove("notice");
    status.textContent = "Searching OpenAlex and ranking researchers…";
    try {
      const response = await fetch("/api/research/discover", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({...request, lead_only: true}),
        signal: controller.signal
      });
      if (!response.headers.get("Content-Type")?.includes("application/json")) {
        throw new Error("Live search is unavailable. Try again shortly.");
      }
      const data = await response.json();
      if (controller.signal.aborted) return;
      if (!response.ok) throw new Error(data.error || "Search failed. Try again shortly.");
      lastDiscovery = {data, goal: request.goal, signal: controller.signal, profiles: new Map(), batch: 0};
      showEducationMatches(data.education);
      renderLiveResults(lastDiscovery, Boolean(data.web?.people.length));
      if (broader && !data.papers_checked) {
        const broaden = make("button", "Search within " + broader.name, "search-retry");
        broaden.type = "button";
        broaden.addEventListener("click", () => {
          const widerSearch = {request: {...request, scope: "subfield:" + broader.selection.subfield},
            selection: broader.selection};
          restoreSearch(widerSearch);
          runSearch(widerSearch);
        });
        status.textContent = "No works matched the OpenAlex topic “" + (data.scope || selection.topic) + "”.";
        status.append(" ", broaden);
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      status.classList.add("notice");
      status.textContent = error instanceof TypeError ? "Could not reach the search server. Try again shortly." : error.message;
      retry.hidden = false;
    } finally {
      if (activeRequest === controller) spinner.hidden = true;
    }
  }
  retry.addEventListener("click", () => runSearch(currentSearch));
  return runSearch;
}

function profileSection(title, content) {
  const section = make("section", undefined, "profile-section");
  section.append(make("h4", title), ...content);
  return section;
}

function profileEvidence(items, missing) {
  if (!items.length) return [make("p", missing, "profile-missing")];
  const list = make("ul", undefined, "profile-evidence");
  const bySource = new Map();
  for (const item of items) {
    const group = bySource.get(item.source.url) || {source: item.source, statements: []};
    group.statements.push(item.text);
    bySource.set(item.source.url, group);
  }
  for (const {source, statements} of bySource.values()) {
    const row = make("li");
    row.append(...statements.map(statement => make("p", statement)),
      externalLink(source.title, source.url, "discovery-source"));
    list.append(row);
  }
  return [list];
}

function profileClaim(claim, missing) {
  if (!claim) return [make("p", missing, "profile-missing")];
  const content = [make("p", claim.text), externalLink(claim.paper.title, claim.paper.url, "discovery-source")];
  if (claim.quote) {
    const evidence = make("details", undefined, "qa-evidence");
    evidence.append(make("summary", "View supporting excerpt"), make("blockquote", claim.quote));
    content.push(evidence);
  }
  return content;
}

function renderAuthorProfile(profile) {
  const article = make("article", undefined, "author-profile");
  const links = make("div", undefined, "person-line");
  links.append(externalLink("OpenAlex", profile.url, "discovery-source"));
  if (profile.homepage) links.append(externalLink("Author homepage", profile.homepage, "discovery-source"));
  if (profile.orcid_url) links.append(externalLink("ORCID", profile.orcid_url, "discovery-source"));
  article.append(links);

  const works = make("ul", undefined, "profile-evidence");
  for (const paper of profile.papers) {
    const row = make("li");
    row.append(externalLink(paper.title, paper.url, "profile-paper"));
    const metadata = paperMetadata(paper, paper.date || paper.year);
    if (metadata) row.append(metadata);
    works.append(row);
  }
  const overlap = "No overlap with your search description could be established from the available papers.";
  const relationship = entry => ({text: entry.name + " · " + entry.relationship, source: entry.source});
  const background = profileEvidence(profile.background, "No public background evidence found.");
  if (profile.background_from_publications) {
    background.unshift(make("p", "Background based on publication records.", "profile-missing"));
  }
  const grid = make("div", undefined, "profile-grid");
  grid.append(
    profileSection("Background", background),
    profileSection(profile.recent ? "Recent representative work" : "Selected work",
      works.childElementCount ? [works] : [make("p", "No publications found for this author.", "profile-missing")]),
    profileSection("Research overlap", profileClaim(profile.fit, overlap)),
    profileSection("What to ask", profileClaim(profile.opener, "No evidence-backed question is available.")),
    profileSection("Advisors", profileEvidence(profile.advisors.map(relationship),
      "No public source confirmed an advisor.")),
    profileSection("Collaborators", [
      ...profileEvidence(profile.collaborators.map(relationship), "No public source confirmed a research collaborator."),
      ...profileEvidence(profile.coauthors.map(relationship), "No coauthors found on the selected work.")
    ])
  );
  article.append(grid);
  return article;
}

async function fetchResearcherProfile(author, search) {
  const response = await fetch("/api/research/profile", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({name: author.name, author: author.id, project: search.goal,
      work_id: author.papers?.[0]?.work_id || ""}),
    signal: search.signal
  });
  if (!response.headers.get("Content-Type")?.includes("application/json")) {
    throw new Error("The researcher profile is unavailable.");
  }
  const result = await response.json();
  if (!response.ok || result.profile?.id !== author.id) {
    throw new Error(result.error || "The researcher profile could not be loaded.");
  }
  return result.profile;
}

function expandableProfile(author, search) {
  const button = make("button", author.name, "person-name profile-toggle");
  button.type = "button";
  const label = make("span", "View profile", "profile-toggle-label");
  button.append(label);
  button.setAttribute("aria-expanded", "false");
  const panel = make("div", undefined, "profile-panel");
  panel.id = "profile-" + author.id;
  panel.hidden = true;
  button.setAttribute("aria-controls", panel.id);

  const status = make("p", undefined, "profile-status");
  status.setAttribute("role", "status");
  const output = make("div");
  const questions = researcherQuestions(author, search.data.topic, author.papers?.map(paper => paper.work_id));
  panel.append(status, output, questions);
  let loaded = false;
  let loading = false;

  async function loadProfile() {
    if (loaded || loading) return;
    loading = true;
    status.classList.remove("notice");
    status.textContent = "Loading background, papers, and research connections…";
    const pending = search.profiles.get(author.id) || fetchResearcherProfile(author, search);
    search.profiles.set(author.id, pending);
    try {
      const profile = await pending;
      if (search.signal.aborted || !panel.isConnected) return;
      output.replaceChildren(renderAuthorProfile(profile));
      loaded = true;
      status.textContent = "";
    } catch (error) {
      if (search.profiles.get(author.id) === pending) search.profiles.delete(author.id);
      if (search.signal.aborted || !panel.isConnected) return;
      status.classList.add("notice");
      status.textContent = error instanceof TypeError ? "Could not reach the search server." : error.message;
      const retry = make("button", "Retry", "search-retry");
      retry.type = "button";
      retry.addEventListener("click", loadProfile);
      status.append(" ", retry);
    } finally {
      loading = false;
    }
  }

  button.addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    button.setAttribute("aria-expanded", String(!panel.hidden));
    label.textContent = panel.hidden ? "View profile" : "Hide profile";
    if (!panel.hidden) loadProfile();
  });
  return {button, panel};
}

initSearchPage(find("research-form"));

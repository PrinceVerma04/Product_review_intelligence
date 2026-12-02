"""End-to-end API tests: sample video -> job queue -> full pipeline -> report / evidence / chat."""

from tests.conftest import drain

SAMPLE = "demoVideo01"


def analyze(client, url=SAMPLE, **body):
    return client.post("/api/analyze", json={"url": url, **body})


def run_sample(client, url=SAMPLE, **body):
    resp = analyze(client, url, **body)
    assert resp.status_code in (200, 202), resp.text
    drain(client)
    job = resp.json()
    if job["job_id"]:
        job = client.get(f"/api/jobs/{job['job_id']}").json()
    assert job["status"] == "completed", job
    return job


def test_health_and_config(client):
    assert client.get("/api/health").json()["status"] == "ok"
    cfg = client.get("/api/config").json()
    assert cfg["youtube_configured"] is False and cfg["samples_available"] is True
    assert "api_key" not in str(cfg).lower()
    assert len(client.get("/api/samples").json()) == 6


def test_full_analysis_report(client):
    resp = analyze(client)
    assert resp.status_code == 202
    job = resp.json()
    assert job["status"] == "queued" and job["stages"][0]["state"] == "pending"
    drain(client)
    job = client.get(f"/api/jobs/{job['job_id']}").json()
    assert job["status"] == "completed" and job["progress"] == 1.0
    assert all(s["state"] == "done" for s in job["stages"])

    data = client.get(f"/api/videos/{SAMPLE}/summary").json()
    report = data["report"]
    assert data["language"] == "en" and report["generation"]["method"] == "extractive"
    for section in ("quick_summary", "key_positives", "key_negatives", "aspects", "reviewer_perspective",
                    "community_perspective", "common_experiences", "conflicts", "useful_comments",
                    "transcript_moments", "limitations", "evidence", "disclaimer"):
        assert section in report, section
    assert report["products"][0]["name"] == "Zenvo X5 Pro"
    assert 3 <= len(report["quick_summary"]) <= 5

    # every cited evidence id resolves to evidence shipped with the report
    cited = set()
    for section in ("quick_summary", "key_positives", "key_negatives", "reviewer_perspective",
                    "community_perspective", "common_experiences", "conflicts"):
        for claim in report[section]:
            cited.update(claim["evidence_ids"])
    for row in report["aspects"]:
        cited.update(row["evidence_ids"])
    assert cited and cited <= set(report["evidence"])

    # transcript evidence links to real timestamps; comment evidence links to the comment
    for m in report["transcript_moments"]:
        assert m["url"].startswith(f"https://www.youtube.com/watch?v={SAMPLE}&t=")
        assert m["timestamp"]
    comment_ev = [e for e in report["evidence"].values() if e["source"] == "comment"]
    assert comment_ev and all("&lc=" in e["url"] for e in comment_ev)

    # the planted reviewer-vs-community heating conflict is reported, without picking a winner
    heating = [c for c in report["conflicts"] if c["aspect"] == "heating"]
    assert heating and heating[0]["type"] == "reviewer_vs_community"
    assert "does not establish" in heating[0]["text"]

    # prompt-injection comment never becomes evidence for claims, and no author data is exposed
    texts = " ".join(e["text"] for e in report["evidence"].values()).lower()
    assert "ignore previous instructions" not in texts
    assert "author" not in str(report["evidence"])
    assert report["statistics"]["injection_flagged"] >= 1

    md = client.get(f"/api/videos/{SAMPLE}/summary.md").text
    assert md.startswith("# Product Summary") and "| Aspect | Sentiment | Evidence | Confidence |" in md


def test_resources_and_cache(client):
    run_sample(client)
    video = client.get(f"/api/videos/{SAMPLE}").json()
    assert video["is_sample"] and video["analyses"][0]["status"] == "completed"
    aspects = client.get(f"/api/videos/{SAMPLE}/aspects").json()
    names = {a["name"] for a in aspects["aspects"]}
    assert {"battery", "heating", "camera"} <= names
    comments = client.get(f"/api/videos/{SAMPLE}/comments?limit=5").json()
    assert comments["total"] > 10 and len(comments["items"]) == 5
    assert comments["items"][0]["score"] >= comments["items"][-1]["score"]
    neg_battery = client.get(f"/api/videos/{SAMPLE}/comments?aspect=battery&sentiment=negative").json()
    assert all(c["aspects"]["battery"]["label"] == "negative" for c in neg_battery["items"])
    transcript = client.get(f"/api/videos/{SAMPLE}/transcript").json()
    assert transcript["status"] == "ok" and transcript["segments"][0]["url"].endswith("&t=0s")
    ev = client.get(f"/api/videos/{SAMPLE}/evidence?source=transcript&limit=3").json()["items"]
    assert len(ev) == 3 and all(e["source"] == "transcript" for e in ev)

    # cached: same request returns immediately without a job
    again = analyze(client)
    assert again.status_code == 200 and again.json()["cached"] is True and again.json()["job_id"] is None


def test_other_language_reuses_analysis(client):
    first = run_sample(client)
    resp = analyze(client, language="hi")
    assert resp.status_code == 202 and resp.json()["job_type"] == "summary"
    drain(client)
    data = client.get(f"/api/videos/{SAMPLE}/summary?language=hi").json()
    assert data["analysis_id"] == first["analysis_id"]
    assert data["report"]["language"] == "hi"
    assert any("ऀ" <= ch <= "ॿ" for ch in data["report"]["quick_summary"][0]["text"])
    resp = client.post(f"/api/videos/{SAMPLE}/summary", json={"language": "hinglish"})
    drain(client)
    hinglish = client.get(f"/api/videos/{SAMPLE}/summary?language=hinglish").json()["report"]
    assert not any("ऀ" <= ch <= "ॿ" for c in hinglish["quick_summary"] for ch in c["text"])


def test_comparison_video(client):
    run_sample(client, "demoVideo06")
    report = client.get("/api/videos/demoVideo06/summary").json()["report"]
    assert [p["key"] for p in report["products"]] == ["A", "B"]
    assert report["comparison"]
    assert any(r["product_key"] == "B" for r in report["aspects"])


def test_chat(client):
    run_sample(client)
    resp = client.post(f"/api/videos/{SAMPLE}/chat", json={"question": "How is the battery?"})
    body = resp.json()
    assert resp.status_code == 200 and body["method"] == "extractive"
    assert "battery" in body["intent"]["aspects"] and body["evidence"]
    assert not body["insufficient_evidence"]
    hindi = client.post(f"/api/videos/{SAMPLE}/chat", json={"question": "heating ke baare mein log kya shikayat kar rahe hain?"}).json()
    assert hindi["language"] == "hinglish" and hindi["intent"]["sentiment"] == "negative"
    unrelated = client.post(f"/api/videos/{SAMPLE}/chat", json={"question": "What is the capital of France?"}).json()
    assert unrelated["insufficient_evidence"]


def test_error_handling(client):
    bad = analyze(client, "https://vimeo.com/123")
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_url"
    no_key = analyze(client, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert no_key.status_code == 503 and no_key.json()["error"]["code"] == "configuration_error"
    assert client.get("/api/videos/dQw4w9WgXcQ/summary").status_code == 404
    assert client.get("/api/jobs/nope").status_code == 404
    invalid = client.post("/api/analyze", json={"url": "x" * 5000})
    assert invalid.status_code == 422 and "Traceback" not in invalid.text
    assert client.get("/api/videos/not-an-id!!/summary").status_code in (404, 422)
    long_q = client.post(f"/api/videos/{SAMPLE}/chat", json={"question": "a" * 600})
    assert long_q.status_code == 422


def test_rate_limit(client, settings):
    settings.pipeline.rate_limits.analyze_per_minute = 2
    codes = [analyze(client, "https://vimeo.com/x").status_code for _ in range(4)]
    assert codes[-1] == 429


def test_transcript_upload(client):
    run_sample(client)
    srt = "1\n00:00:01,000 --> 00:00:04,000\nUploaded line one.\n\n2\n00:00:05,000 --> 00:00:08,000\nLine two.\n"
    resp = client.post(f"/api/videos/{SAMPLE}/transcript", json={"format": "srt", "content": srt})
    assert resp.status_code == 200 and resp.json()["segments"] == 2


def test_metrics_endpoint(client):
    run_sample(client)
    data = client.get(f"/api/videos/{SAMPLE}/metrics").json()
    stages = data["metrics"]["stages"]
    for stage in ("extract_video_info", "fetch_comments", "find_relevant_comments", "cluster_opinions",
                  "generate_summary"):
        assert stage in stages and "duration_ms" in stages[stage]
    assert data["metrics"]["cache"]["misses"] >= 1


def test_security_headers(client):
    resp = client.get("/api/health")
    assert resp.headers["x-content-type-options"] == "nosniff"
    big = client.post("/api/analyze", content=b"x" * (4 * 1024 * 1024),
                      headers={"content-type": "application/json"})
    assert big.status_code == 413


def test_report_contract_guarantees(client):
    """Regression tests for issues found while building the frontend against real responses."""
    run_sample(client, "demoVideo06")
    report = client.get("/api/videos/demoVideo06/summary").json()["report"]
    # every id referenced anywhere in the report is shipped in report.evidence
    ids = set()
    for row in report["aspects"]:
        for group in row["evidence_keys"].values():
            ids.update(group)
    for c in report["clusters"]:
        ids.update(c["member_ids"])
        ids.add(c["representative_id"])
    for c in report["common_experiences"]:
        ids.update(c["evidence_ids"])
        assert "cluster_key" in c and "independent_count" in c
    ids.discard(None)
    assert ids <= set(report["evidence"])
    # evidence groups agree with the counts (mixed comments are a separate group)
    for row in report["aspects"]:
        com, ek = row["community"], row["evidence_keys"]
        assert len(ek.get("positive", [])) <= com.get("positive", 0)
        assert len(ek.get("negative", [])) <= com.get("negative", 0)
        assert len(ek.get("mixed", [])) <= com.get("mixed", 0)
    # comparison prose names each (aspect, product) once
    for claim in report["quick_summary"]:
        parts = [p.strip(" .") for p in claim["text"].split(":")[-1].replace(" aur ", ",").replace(" and ", ",").split(",")]
        assert len(parts) == len(set(parts)), claim["text"]
    # timezone-aware timestamps
    assert report["video"]["published_at"].endswith("+00:00")


def test_summary_language_error_code_and_localised_limitations(client):
    run_sample(client)
    missing = client.get(f"/api/videos/{SAMPLE}/summary?language=hi")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "summary_not_available"
    never = client.get("/api/videos/dQw4w9WgXcQ/summary")
    assert never.json()["error"]["code"] == "not_found"
    client.post(f"/api/videos/{SAMPLE}/summary", json={"language": "hi"})
    drain(client)
    lims = client.get(f"/api/videos/{SAMPLE}/summary?language=hi").json()["report"]["limitations"]
    assert all(any("ऀ" <= ch <= "ॿ" for ch in lim["message"]) for lim in lims)
    assert all(lim.get("message_en") for lim in lims)


def test_rate_limit_sends_retry_after(client, settings):
    settings.pipeline.rate_limits.analyze_per_minute = 1
    analyze(client, "https://vimeo.com/x")
    resp = analyze(client, "https://vimeo.com/x")
    assert resp.status_code == 429 and 1 <= int(resp.headers["retry-after"]) <= 60

import unittest
import json
from backend.app.services.hierarchical_chunker import HierarchicalChunker, _HTMLTableExtractor


class TestHierarchicalChunker(unittest.TestCase):

    def test_estimate_korean_tokens(self):
        from backend.app.services.chunker.tokenizer_svc import count_tokens

        text = "제1항 이 규칙은 회사의 모든 정규직 및 계약직 근로자에게 적용한다."
        tokens = HierarchicalChunker.estimate_korean_tokens(text)
        self.assertEqual(tokens, count_tokens(text))
        self.assertGreater(tokens, 0)

        eng = "The quick brown fox jumps over the lazy dog."
        eng_tokens = HierarchicalChunker.estimate_korean_tokens(eng)
        self.assertGreaterEqual(eng_tokens, 8)
        self.assertLessEqual(eng_tokens, 16)

        self.assertEqual(HierarchicalChunker.estimate_korean_tokens(""), 0)
        self.assertEqual(HierarchicalChunker.estimate_korean_tokens("   "), 0)

    def test_split_text_into_units_legal(self):
        legal_text = (
            "제3조(적용범위) ① 이 규칙은 모든 근로자에게 적용한다.\n"
            "1. 제1호 사유\n"
            "2. 제2호 사유: 3.14% 이상의 인상률을 적용한다.\n"
            "② 수습기간 중인 자에 대하여는 별도 규정을 준용한다."
        )
        units = HierarchicalChunker.split_text_into_units(legal_text, is_legal=True, max_tokens=512)
        
        # Verify that 3.14% was not split
        self.assertTrue(any("3.14%" in u for u in units))
        # Verify that "적용한다." was not split on "다."
        self.assertFalse(any(u == "다." for u in units))
        # Verify that clause ② is separated
        self.assertTrue(any("②" in u for u in units))
        # Verify that clause ① is present
        self.assertTrue(any("①" in u for u in units))

    def test_split_text_into_units_general(self):
        gen_text = (
            "첫 번째 문장입니다. 석면폐증은 폐에 발생하는 질환이다.\n\n"
            "두 번째 단락의 문장입니다! 세 번째 문장인가요? 그렇습니다."
        )
        units = HierarchicalChunker.split_text_into_units(gen_text, is_legal=False, max_tokens=512)
        self.assertGreaterEqual(len(units), 3)

    def test_force_split_large_sentence(self):
        # Create a single sentence exceeding 512 tokens
        long_sent = "이것은 매우 긴 문장이며, " * 100 + "최종적으로 종결된다."
        units = HierarchicalChunker.split_text_into_units(long_sent, max_tokens=100)
        self.assertGreater(len(units), 1)
        for u in units:
            self.assertLessEqual(HierarchicalChunker.estimate_korean_tokens(u), 105)

    def test_table_search_text_generation(self):
        raw_html = (
            "<table>"
            "<tr><th>구분</th><th>지급액</th><th>비고</th></tr>"
            "<tr><td>기본급</td><td>3,000,000</td><td>정기지급</td></tr>"
            "<tr><td>상여금</td><td>1,000,000</td><td>성과연동</td></tr>"
            "</table>"
        )
        search_text = HierarchicalChunker.generate_table_search_text(
            raw_html=raw_html,
            caption="급여 지급 기준표",
            footnote="세전 기준 금액임"
        )
        self.assertIn("**[표 제목: 급여 지급 기준표]**", search_text)
        self.assertIn("| 구분 | 지급액 | 비고 |", search_text)
        self.assertIn("| 기본급 | 3,000,000 | 정기지급 |", search_text)
        self.assertIn("**[표 각주: 세전 기준 금액임]**", search_text)

    def test_legal_chunking_hierarchy(self):
        chunker = HierarchicalChunker(doc_id="test_legal_doc")
        sample_content_list = [
            {
                "type": "text",
                "text": "제1장 총칙",
                "text_level": 1,
                "page_idx": 0,
            },
            {
                "type": "text",
                "text": "제1조(목적) ① 이 규칙은 근로자의 기본적 생활을 보장함을 목적으로 한다. ② 근로조건은 근로자와 사용자가 동등한 지위에서 자유의사로 결정한다.",
                "page_idx": 0,
            },
            {
                "type": "table",
                "table_body": "<table><tr><th>등급</th><th>기준</th></tr><tr><td>1급</td><td>중증</td></tr></table>",
                "table_caption": "장해등급표",
                "page_idx": 1,
            },
            {
                "type": "text",
                "text": "제2조(정의) 이 규칙에서 사용하는 용어의 뜻은 다음과 같다.\n1. 근로자란 직업의 종류와 관계없이 임금을 목적으로 사업이나 사업장에 근로를 제공하는 사람을 말한다.",
                "page_idx": 1,
            }
        ]

        etl_res = chunker.chunk_content_list(sample_content_list, doc_title="취업규칙", strategy="legal")

        self.assertEqual(etl_res["strategy"], "legal")
        self.assertIn("sections", etl_res)
        self.assertIn("parent_chunks", etl_res)
        self.assertIn("child_chunks", etl_res)

        sections = etl_res["sections"]
        parents = etl_res["parent_chunks"]
        children = etl_res["child_chunks"]

        self.assertGreaterEqual(len(sections), 1)
        self.assertGreaterEqual(len(parents), 2)
        self.assertGreaterEqual(len(children), 3)

        # Verify bidirectional links:
        for p in parents:
            # Each parent must have a valid section_id in sections
            self.assertTrue(any(s["id"] == p["section_id"] for s in sections))
            # Each parent's child_chunk_ids must exist in children
            for cid in p["child_chunk_ids"]:
                self.assertTrue(any(c["chunk_id"] == cid for c in children))

        for c in children:
            # Each child must point to a valid parent_chunk_id
            self.assertTrue(any(p["parent_chunk_id"] == c["parent_chunk_id"] for p in parents))
            self.assertEqual(c["parent_id"], c["parent_chunk_id"])
            # Each child must point to a valid section_id
            self.assertTrue(any(s["id"] == c["section_id"] for s in sections))

        # Check atomic table
        table_child = next(c for c in children if c["chunk_type"] == "table")
        self.assertTrue(table_child["is_atomic_table"])
        self.assertTrue(table_child["is_table"])
        self.assertIn("장해등급표", table_child["text"])
        self.assertIn("<table>", table_child["raw_html"])

    def test_general_chunking_hierarchy(self):
        chunker = HierarchicalChunker(doc_id="test_gen_doc")
        sample_content_list = [
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1. 서론"}], "level": 1},
                "page_idx": 0
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": "본 연구는 석면 질환의 위험성을 평가한다. 연구 방법은 통계 분석을 따른다."}]},
                "page_idx": 0
            },
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1.1 분석 방법론"}], "level": 3},
                "page_idx": 1
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": "분석 방법론에 대한 상세 내용입니다."}]},
                "page_idx": 1
            }
        ]

        etl_res = chunker.chunk_content_list(sample_content_list, doc_title="석면연구보고서", strategy="general")
        self.assertIn("sections", etl_res)
        self.assertIn("parent_chunks", etl_res)
        self.assertIn("child_chunks", etl_res)
        self.assertGreaterEqual(len(etl_res["sections"]), 1)
        self.assertGreaterEqual(len(etl_res["parent_chunks"]), 1)
        self.assertGreaterEqual(len(etl_res["child_chunks"]), 2)

    def test_reindex_etl_result(self):
        chunker = HierarchicalChunker(doc_id="reindex_test")
        sample_content_list = [
            {"type": "text", "text": "제1장 총칙", "text_level": 1, "page_idx": 0},
            {"type": "text", "text": "제1조(목적) ① 목적 내용입니다.", "page_idx": 0},
            {"type": "text", "text": "제2조(적용) ① 적용 내용입니다.", "page_idx": 1},
        ]
        etl_res = chunker.chunk_content_list(sample_content_list, strategy="legal")

        # Mutate IDs to simulate manual edit desynchronization
        etl_res["child_chunks"][0]["chunk_id"] = "custom_c999"
        etl_res["parent_chunks"][0]["child_chunk_ids"][0] = "custom_c999"

        reindexed = HierarchicalChunker.reindex_etl_result(etl_res)

        # Check that IDs are sequential
        self.assertEqual(reindexed["sections"][0]["id"], f"{reindexed['doc_id']}_s00")
        self.assertEqual(reindexed["parent_chunks"][0]["parent_chunk_id"], f"{reindexed['doc_id']}_p0001")
        self.assertEqual(reindexed["child_chunks"][0]["chunk_id"], f"{reindexed['doc_id']}_c0001")

        # Check that cross references are correctly remapped
        first_child = reindexed["child_chunks"][0]
        first_parent = reindexed["parent_chunks"][0]
        self.assertEqual(first_child["parent_chunk_id"], first_parent["parent_chunk_id"])
        self.assertIn(first_child["chunk_id"], first_parent["child_chunk_ids"])

    def test_export_to_jsonl(self):
        chunker = HierarchicalChunker(doc_id="jsonl_test")
        sample_content_list = [
            {"type": "text", "text": "제1장 총칙", "text_level": 1, "page_idx": 0},
            {"type": "text", "text": "제1조(목적) ① 이 규칙은 사원의 복지를 증진함을 목적으로 한다. ② 근로조건을 명확히 규정한다.", "page_idx": 0},
        ]
        etl_res = chunker.chunk_content_list(sample_content_list, doc_title="사규", strategy="legal")
        jsonl_str = chunker.export_to_jsonl(etl_res)

        lines = [line.strip() for line in jsonl_str.split("\n") if line.strip()]
        self.assertGreaterEqual(len(lines), 1)

        for line in lines:
            record = json.loads(line)
            # Verify Small-to-Big Retrieval required fields:
            self.assertIn("id", record)
            self.assertIn("doc_id", record)
            self.assertEqual(record["doc_id"], "jsonl_test")
            self.assertIn("doc_title", record)
            self.assertEqual(record["doc_title"], "사규")
            self.assertIn("parent_chunk_id", record)
            self.assertIn("section_id", record)
            self.assertIn("section_title", record)
            self.assertIn("breadcrumbs", record)
            self.assertIn("breadcrumbs_str", record)
            self.assertIn("text", record)
            self.assertIn("parent_context_text", record)
            self.assertIn("token_estimate", record)
            self.assertIn("parent_token_estimate", record)
            self.assertNotIn("is_atomic_table", record)
            self.assertNotIn("chunk_type", record)
            self.assertNotIn("tables", record.get("metadata", {}))
            self.assertIn("metadata", record)
            self.assertEqual(record["metadata"]["doc_id"], "jsonl_test")
            self.assertEqual(record["metadata"]["doc_title"], "사규")
            self.assertEqual(record["metadata"]["type"], "article")
            self.assertFalse(record["metadata"]["has_tables"])
            self.assertEqual(record["metadata"]["table_count"], 0)

        # Test summary and parent_summary in JSONL export
        etl_res["child_chunks"][0]["summary"] = "자식 청크 요약본"
        etl_res["parent_chunks"][0]["summary"] = "부모 청크 요약본"
        jsonl_with_summary = chunker.export_to_jsonl(etl_res)
        summary_record = json.loads(jsonl_with_summary.split("\n")[0])
        self.assertEqual(summary_record.get("summary"), "자식 청크 요약본")
        self.assertEqual(summary_record.get("parent_summary"), "부모 청크 요약본")

    def test_export_to_jsonl_table_footnote(self):
        chunker = HierarchicalChunker(doc_id="tbl_jsonl_test")
        sample_content_list = [
            {
                "type": "table",
                "table_caption": [{"type": "text", "content": "임금표"}],
                "table_footnote": [{"type": "text", "content": "* 세전 기준, 수당 별도"}],
                "html": "<table><tr><th>직급</th><th>금액</th></tr><tr><td>사원</td><td>300</td></tr></table>",
                "page_idx": 0,
            }
        ]
        etl_res = chunker.chunk_content_list(sample_content_list, doc_title="보수규정", strategy="general")
        jsonl_str = chunker.export_to_jsonl(etl_res)
        lines = [json.loads(line) for line in jsonl_str.split("\n") if line.strip()]
        self.assertEqual(len(lines), 1)
        record = lines[0]
        self.assertEqual(record["metadata"]["type"], "table")
        self.assertTrue(record["metadata"]["has_tables"])
        self.assertEqual(record["metadata"]["table_count"], 1)
        self.assertNotIn("is_atomic_table", record)
        self.assertNotIn("chunk_type", record)
        self.assertNotIn("table_caption", record)
        self.assertNotIn("table_footnote", record)
        self.assertNotIn("table_caption", record["metadata"])
        self.assertNotIn("table_footnote", record["metadata"])
        self.assertNotIn("tables", record["metadata"])
        self.assertIn("tables", record)
        self.assertEqual(len(record["tables"]), 1)
        self.assertEqual(record["tables"][0]["caption"], "임금표")
        self.assertEqual(record["tables"][0]["footnote"], "* 세전 기준, 수당 별도")
        self.assertNotIn("table_type", record["tables"][0])
        self.assertIn("**[표 각주: * 세전 기준, 수당 별도]**", record["text"])

    def test_huge_table_promoted_to_parent(self):
        # Create a table exceeding 2048 tokens
        large_rows = "".join(f"<tr><td>항목{i}</td><td>상세설명내용_{i}_데이터테스트</td><td>비고{i}</td></tr>" for i in range(250))
        huge_html = f"<table><thead><tr><th>항목</th><th>내용</th><th>비고</th></tr></thead><tbody>{large_rows}</tbody></table>"
        self.assertGreater(HierarchicalChunker.estimate_korean_tokens(huge_html), 2048)

        sample_content_list = [
            {"type": "text", "text": "제1장 총칙", "text_level": 1, "page_idx": 0},
            {"type": "text", "text": "제1조(목적) 서두 설명 문단입니다.", "page_idx": 0},
            {"type": "table", "table_body": huge_html, "table_caption": "초대형기준표", "page_idx": 0},
            {"type": "text", "text": "제2조(후속) 후속 설명 문단입니다.", "page_idx": 0},
        ]
        chunker = HierarchicalChunker(doc_id="huge_table_doc")
        etl_res = chunker.chunk_content_list(sample_content_list, strategy="legal")

        # Table child should exist and be atomic
        table_child = next(c for c in etl_res["child_chunks"] if c["chunk_type"] == "table")
        self.assertTrue(table_child["is_atomic_table"])

        # Table parent should be standalone (containing only the table child)
        table_parent = next(p for p in etl_res["parent_chunks"] if table_child["chunk_id"] in p["child_chunk_ids"])
        self.assertEqual(len(table_parent["child_chunk_ids"]), 1)
        self.assertIn(table_child["chunk_id"], table_parent["child_chunk_ids"])

    def test_reindex_preserves_physical_order(self):
        chunker = HierarchicalChunker(doc_id="order_test")
        # Simulating out-of-order children resulting from UI edits
        etl_res = {
            "doc_id": "test_doc",
            "doc_title": "테스트",
            "strategy": "legal",
            "sections": [
                {"id": "d_1234_s00", "title": "루트", "level": 0, "parent_chunk_ids": [], "child_chunk_ids": [], "page_range": [1, 1]},
                {"id": "d_1234_s02", "title": "2장", "level": 1, "parent_chunk_ids": ["d_1234_p02"], "child_chunk_ids": ["d_1234_c02"], "page_range": [5, 6]},
                {"id": "d_1234_s01", "title": "1장", "level": 1, "parent_chunk_ids": ["d_1234_p01"], "child_chunk_ids": ["d_1234_c01"], "page_range": [2, 3]},
            ],
            "parent_chunks": [
                {"parent_chunk_id": "d_1234_p02", "id": "d_1234_p02", "section_id": "d_1234_s02", "title": "2장 P", "text": "P2 text", "token_estimate": 20, "child_chunk_ids": ["d_1234_c02"], "page_range": [5, 6]},
                {"parent_chunk_id": "d_1234_p01", "id": "d_1234_p01", "section_id": "d_1234_s01", "title": "1장 P", "text": "P1 text", "token_estimate": 20, "child_chunk_ids": ["d_1234_c01"], "page_range": [2, 3]},
            ],
            "child_chunks": [
                {"chunk_id": "d_1234_c02", "parent_chunk_id": "d_1234_p02", "parent_id": "d_1234_p02", "section_id": "d_1234_s02", "chunk_type": "paragraph", "text": "Page 5 text", "token_estimate": 10, "page_number": 5, "breadcrumbs": []},
                {"chunk_id": "d_1234_c01", "parent_chunk_id": "d_1234_p01", "parent_id": "d_1234_p01", "section_id": "d_1234_s01", "chunk_type": "paragraph", "text": "Page 2 text", "token_estimate": 10, "page_number": 2, "breadcrumbs": []},
            ]
        }

        reindexed = HierarchicalChunker.reindex_etl_result(etl_res)

        # After reindexing, items should be sorted by physical page order:
        # Section on page 2 (1장) should come before Section on page 5 (2장)
        self.assertEqual(reindexed["sections"][1]["title"], "1장")
        self.assertEqual(reindexed["sections"][2]["title"], "2장")

        # Child on page 2 should become c0001
        self.assertEqual(reindexed["child_chunks"][0]["page_number"], 2)
        self.assertEqual(reindexed["child_chunks"][0]["chunk_id"], f"{reindexed['doc_id']}_c0001")
        self.assertEqual(reindexed["child_chunks"][1]["page_number"], 5)
        self.assertEqual(reindexed["child_chunks"][1]["chunk_id"], f"{reindexed['doc_id']}_c0002")

    def test_e2e_full_lifecycle_flow(self):
        """
        Phase 3 E2E 테스트:
        3단계 청킹 생성 -> 수동 분할 -> 수동 병합 & Auto-prune -> 상위 섹션 재지정 (Cascading Sync) -> Re-index -> JSONL 내보내기
        """
        chunker = HierarchicalChunker(doc_id="e2e_doc")
        sample_content = [
            {"type": "text", "text": "제1장 총칙", "text_level": 1, "page_idx": 0},
            {"type": "text", "text": "제1조(목적) ① 본 규칙은 근로자의 권익을 보호하고 회사의 건전한 발전을 목적으로 한다.\n② 근로조건은 법정 기준 이상이어야 한다.", "page_idx": 0},
            {"type": "table", "table_body": "<table><tr><th>직급</th><th>기본급</th></tr><tr><td>사원</td><td>250만원</td></tr></table>", "table_caption": "기본급표", "page_idx": 0},
            {"type": "text", "text": "제2장 복무", "text_level": 1, "page_idx": 1},
            {"type": "text", "text": "제2조(성실의무) ① 근로자는 직무를 성실히 수행해야 한다.", "page_idx": 1},
        ]

        # 1. 3단계 청킹 생성
        etl_res = chunker.chunk_content_list(sample_content, doc_title="취업규칙", strategy="legal")
        # sections includes root doc section (level 0) + 제1장 (level 1) + 제2장 (level 1) -> 3 sections
        self.assertEqual(len(etl_res["sections"]), 3)
        self.assertGreaterEqual(len(etl_res["parent_chunks"]), 2)
        self.assertGreaterEqual(len(etl_res["child_chunks"]), 3)

        # 표 원자성 검증
        table_chunk = next(c for c in etl_res["child_chunks"] if c["chunk_type"] == "table")
        self.assertTrue(table_chunk["is_atomic_table"])
        self.assertIn("기본급표", table_chunk["text"])
        self.assertIn("<table>", table_chunk["raw_html"])

        # 2. Split Chunk 시뮬레이션: 첫 번째 Child 분할
        c0 = etl_res["child_chunks"][0]
        p0_id = c0["parent_chunk_id"]
        c0_split_1 = {**c0, "chunk_id": f"{c0['chunk_id']}_1", "text": "제1조(목적) ① 본 규칙은 근로자의 권익을 보호하고"}
        c0_split_2 = {**c0, "chunk_id": f"{c0['chunk_id']}_2", "text": "회사의 건전한 발전을 목적으로 한다."}
        etl_res["child_chunks"] = [c0_split_1, c0_split_2] + etl_res["child_chunks"][1:]

        # 상위 Parent의 child_chunk_ids 갱신
        p0 = next(p for p in etl_res["parent_chunks"] if (p["parent_chunk_id"] == p0_id or p.get("id") == p0_id))
        p0["child_chunk_ids"] = [c0_split_1["chunk_id"], c0_split_2["chunk_id"]] + [cid for cid in p0["child_chunk_ids"] if cid != c0["chunk_id"]]

        self.assertIn(c0_split_1["chunk_id"], p0["child_chunk_ids"])
        self.assertIn(c0_split_2["chunk_id"], p0["child_chunk_ids"])

        # 3. Merge Chunk 시뮬레이션: c0_split_1과 c0_split_2를 다시 병합
        merged_c = {**c0_split_1, "chunk_id": c0["chunk_id"], "text": "제1조(목적) ① 본 규칙은 근로자의 권익을 보호하고 회사의 건전한 발전을 목적으로 한다."}
        etl_res["child_chunks"] = [merged_c] + etl_res["child_chunks"][2:]
        p0["child_chunk_ids"] = [merged_c["chunk_id"]] + [cid for cid in p0["child_chunk_ids"] if cid not in (c0_split_1["chunk_id"], c0_split_2["chunk_id"])]

        # 4. 상위 섹션 재지정 시뮬레이션 (Reassign Parent Section)
        # 제1장의 p0를 제2장 섹션(sec2)으로 이동
        sec1 = etl_res["sections"][1]
        sec2 = etl_res["sections"][2]
        target_pid = p0["parent_chunk_id"]
        new_sec_id = sec2["id"]

        # Parent 변경
        p0["section_id"] = new_sec_id
        # 섹션 링크 갱신
        sec1["parent_chunk_ids"] = [pid for pid in sec1["parent_chunk_ids"] if pid != target_pid]
        sec2["parent_chunk_ids"].append(target_pid)

        # 하위 Child 연쇄 갱신 (Cascading Sync)
        for c in etl_res["child_chunks"]:
            if c["parent_chunk_id"] == target_pid:
                c["section_id"] = new_sec_id
                c["breadcrumbs"] = list(sec2["breadcrumbs"])

        for c in etl_res["child_chunks"]:
            if c["parent_chunk_id"] == target_pid:
                self.assertEqual(c["section_id"], new_sec_id)
                self.assertEqual(c["breadcrumbs"], sec2["breadcrumbs"])

        # 5. Re-index 시뮬레이션
        reindexed = HierarchicalChunker.reindex_etl_result(etl_res)
        self.assertTrue(reindexed["sections"][0]["id"].endswith("_s00"))
        self.assertTrue(reindexed["parent_chunks"][0]["parent_chunk_id"].endswith("_p0001"))
        self.assertTrue(reindexed["child_chunks"][0]["chunk_id"].endswith("_c0001"))

        # 6. JSONL 출력 검증
        jsonl_str = chunker.export_to_jsonl(reindexed)
        lines = [line.strip() for line in jsonl_str.split("\n") if line.strip()]
        self.assertEqual(len(lines), len(reindexed["child_chunks"]))

        for line in lines:
            record = json.loads(line)
            self.assertIn("parent_context_text", record)
            self.assertIn("breadcrumbs_str", record)
            self.assertGreater(len(record["parent_context_text"]), 0)

    def test_normalize_text_for_embedding(self):
        # 1. Hyphenated word across line break
        raw_text = "This is a multi-\nlingual embedding model test."
        norm = HierarchicalChunker.normalize_text_for_embedding(raw_text)
        self.assertEqual(norm, "This is a multilingual embedding model test.")

        # 2. Korean sentence with line breaks and multiple spaces
        korean_raw = "제1조(목적) 이 조례는 청년의\n\n권익증진과  사회참여를\n보장함을 목적으로 한다."
        norm_k = HierarchicalChunker.normalize_text_for_embedding(korean_raw)
        self.assertEqual(norm_k, "제1조(목적) 이 조례는 청년의 권익증진과 사회참여를 보장함을 목적으로 한다.")
        self.assertNotIn("\n", norm_k)

    def test_normalize_parent_text(self):
        parent_raw = (
            "[취업규칙 > 제1장]\n\n"
            "제1조(목적) 이 규칙은 회사의\n업무 능률 향상을 목적으로 한다.\n\n"
            "제2조(정의) 용어의 정의는 다음과 같다.\n"
            "1. 근로자란 임금을 목적으로\n근로를 제공하는 자를 말한다.\n"
            "2. 사용자란 사업주를 말한다."
        )
        norm_p = HierarchicalChunker.normalize_parent_text(parent_raw)
        
        # 문단 간 빈 줄(\n\n) 유지 확인
        self.assertIn("\n\n", norm_p)
        # 문장 중간 임의 개행 제거(공백 치환) 확인
        self.assertIn("회사의 업무 능률 향상", norm_p)
        self.assertIn("임금을 목적으로 근로를 제공하는 자", norm_p)
        # 목록 항목 번호 앞 줄바꿈 유지 확인
        self.assertIn("\n1. 근로자란", norm_p)
        self.assertIn("\n2. 사용자란", norm_p)

    def test_child_chunks_have_no_newlines_in_etl(self):
        sample_content_list = [
            {"type": "text", "text": "제1장 총칙", "text_level": 1, "page_idx": 0},
            {
                "type": "text",
                "text": "제1조(목적) 이 조례는 청년의\n권익증진과 능동적인\n사회참여 기회를 보장함을\n목적으로 한다.",
                "page_idx": 0,
            },
            {
                "type": "table",
                "table_body": "<table><tr><th>등급</th><th>기준</th></tr><tr><td>1급</td><td>중증</td></tr></table>",
                "table_caption": "장해등급표",
                "page_idx": 1,
            },
            {
                "type": "text",
                "text": "제2조(정의) 이 규칙에서 사용하는\n용어의 뜻은 다음과 같다.\n1. 청년이란 19세 이상\n34세 이하인 사람을 말한다.",
                "page_idx": 1,
            }
        ]
        chunker = HierarchicalChunker(doc_id="newline_test_doc")
        etl_res = chunker.chunk_content_list(sample_content_list, doc_title="조례집", strategy="legal")

        # 일반 문단 Child Chunk에 줄바꿈이 전혀 없어야 함 (표 청크는 Markdown Table 구조적 개행 유지)
        self.assertGreater(len(etl_res["child_chunks"]), 0)
        for child in etl_res["child_chunks"]:
            if not child.get("is_table"):
                self.assertNotIn("\n", child["text"], f"Child chunk {child['chunk_id']} contains newline: {child['text']}")
                self.assertNotIn("\r", child["text"])

        # Parent Chunk에는 문단/목록 구조적 개행(\n\n 또는 \n)이 존재해야 함!
        self.assertGreater(len(etl_res["parent_chunks"]), 0)
        for parent in etl_res["parent_chunks"]:
            self.assertIn("\n", parent["text"], f"Parent chunk {parent['parent_chunk_id']} should maintain structural newlines")

    def test_multi_page_child_chunk_range(self):
        # 3페이지(page_idx=2)부터 5페이지(page_idx=4)까지 짧은 텍스트가 연속으로 들어와 하나의 청크로 합쳐지는 시나리오
        sample_content_list = [
            {"type": "text", "text": "제1장 총칙", "text_level": 1, "page_idx": 2},
            {"type": "text", "text": "3페이지의 첫 번째 문장입니다.", "page_idx": 2},
            {"type": "text", "text": "4페이지의 두 번째 문장입니다.", "page_idx": 3},
            {"type": "text", "text": "5페이지의 세 번째 문장입니다.", "page_idx": 4},
        ]
        chunker = HierarchicalChunker(doc_id="multipage_doc")
        etl_res = chunker.chunk_content_list(sample_content_list, doc_title="다중페이지테스트", strategy="general")

        child_chunks = etl_res["child_chunks"]
        self.assertEqual(len(child_chunks), 1)
        chunk = child_chunks[0]

        # 0-indexed page_idx: 2 -> 3페이지, 4 -> 5페이지
        self.assertEqual(chunk["page_number"], 3)
        self.assertEqual(chunk["page_end"], 5)
        self.assertEqual(chunk["metadata"]["page"], 3)
        self.assertEqual(chunk["metadata"]["page_start"], 3)
        self.assertEqual(chunk["metadata"]["page_end"], 5)
        self.assertEqual(chunk["metadata"]["pages"], [3, 4, 5])

    def test_multi_page_child_chunk_range_legal(self):
        # 법률 문서에서 조항이 3페이지부터 5페이지까지 걸쳐 있는 시나리오
        sample_content_list = [
            {"type": "text", "text": "제1장 총칙", "text_level": 1, "page_idx": 2},
            {"type": "text", "text": "제1조(목적) ① 3페이지의 제1항 내용입니다.", "page_idx": 2},
            {"type": "text", "text": "② 4페이지의 제2항 내용입니다.", "page_idx": 3},
            {"type": "text", "text": "③ 5페이지의 제3항 내용입니다.", "page_idx": 4},
        ]
        chunker = HierarchicalChunker(doc_id="multipage_legal_doc")
        etl_res = chunker.chunk_content_list(sample_content_list, doc_title="법률다중페이지테스트", strategy="legal")

        child_chunks = etl_res["child_chunks"]
        self.assertEqual(len(child_chunks), 1)
        chunk = child_chunks[0]

        self.assertEqual(chunk["page_number"], 3)
        self.assertEqual(chunk["page_end"], 5)
        self.assertEqual(chunk["metadata"]["page"], 3)
        self.assertEqual(chunk["metadata"]["page_start"], 3)
        self.assertEqual(chunk["metadata"]["page_end"], 5)
        self.assertEqual(chunk["metadata"]["pages"], [3, 4, 5])


    def test_reindex_preserves_parent_reordering(self):
        """
        동일 섹션/동일 페이지 내에서 사용자가 Parent 청크의 순서를 수동으로 변경(Move Up/Down)한 경우,
        Re-index 후에도 사용자가 의도한 순서가 유지되는지 검증합니다.
        """
        etl_res = {
            "doc_id": "reorder_doc",
            "doc_title": "순서변경테스트",
            "strategy": "legal",
            "sections": [
                {
                    "id": "d_1111_s01",
                    "title": "제1장",
                    "level": 1,
                    # p02가 p01보다 앞으로 순서 변경됨
                    "parent_chunk_ids": ["d_1111_p02", "d_1111_p01"],
                    "child_chunk_ids": ["d_1111_c02", "d_1111_c01"],
                    "page_range": [2, 2],
                }
            ],
            "parent_chunks": [
                {
                    "parent_chunk_id": "d_1111_p02",
                    "id": "d_1111_p02",
                    "section_id": "d_1111_s01",
                    "title": "제2조",
                    "text": "제2조 내용",
                    "token_estimate": 15,
                    "child_chunk_ids": ["d_1111_c02"],
                    "page_range": [2, 2],
                },
                {
                    "parent_chunk_id": "d_1111_p01",
                    "id": "d_1111_p01",
                    "section_id": "d_1111_s01",
                    "title": "제1조",
                    "text": "제1조 내용",
                    "token_estimate": 15,
                    "child_chunk_ids": ["d_1111_c01"],
                    "page_range": [2, 2],
                },
            ],
            "child_chunks": [
                {
                    "chunk_id": "d_1111_c02",
                    "parent_chunk_id": "d_1111_p02",
                    "parent_id": "d_1111_p02",
                    "section_id": "d_1111_s01",
                    "chunk_type": "paragraph",
                    "text": "제2조 내용입니다.",
                    "page_number": 2,
                    "breadcrumbs": [],
                },
                {
                    "chunk_id": "d_1111_c01",
                    "parent_chunk_id": "d_1111_p01",
                    "parent_id": "d_1111_p01",
                    "section_id": "d_1111_s01",
                    "chunk_type": "paragraph",
                    "text": "제1조 내용입니다.",
                    "page_number": 2,
                    "breadcrumbs": [],
                },
            ],
        }

        reindexed = HierarchicalChunker.reindex_etl_result(etl_res)

        # 재색인 후에도 제2조(p02 -> p001)가 제1조(p01 -> p002)보다 앞에 위치해야 함
        self.assertEqual(reindexed["parent_chunks"][0]["title"], "제2조")
        self.assertEqual(reindexed["parent_chunks"][1]["title"], "제1조")
        self.assertEqual(reindexed["child_chunks"][0]["text"], "제2조 내용입니다.")
        self.assertEqual(reindexed["child_chunks"][1]["text"], "제1조 내용입니다.")
        self.assertEqual(reindexed["sections"][0]["parent_chunk_ids"], [
            reindexed["parent_chunks"][0]["parent_chunk_id"],
            reindexed["parent_chunks"][1]["parent_chunk_id"],
        ])

    def test_index_and_list_blocks_preserved(self):
        """MinerU의 index 및 list 블록이 누락되지 않고 청크에 온전히 포함되는지 검증"""
        content_list_v2 = [
            [
                {
                    "type": "paragraph",
                    "content": {
                        "paragraph_content": [{"type": "text", "content": "제38조(업무상질병판정위원회)① 제37조제1항제2호에 따른 업무상 질병의 인정 여부를 심의하기 위하여 공단 소속기관에 업무상질병판정위원회(이하\"판정위원회\"라 한다)를 둔다."}]
                    },
                    "bbox": [52, 138, 931, 174]
                },
                {
                    "type": "index",
                    "content": {
                        "list_type": "text_list",
                        "list_items": [
                            {"item_type": "text", "item_content": [{"type": "text", "content": "2판정위원회의 심의에서 제외되는 질병과 판정위원회의 심의 절차는 고용노동부령으로 정한다.<개정 2010.6."}]},
                            {"item_type": "text", "item_content": [{"type": "text", "content": "4.>"}]}
                        ]
                    },
                    "bbox": [75, 176, 954, 211]
                },
                {
                    "type": "paragraph",
                    "content": {
                        "paragraph_content": [{"type": "text", "content": "3판정위원회의 구성과 운영에 필요한 사항은 고용노동부령으로 정한다.<개정 2010.6.4.>"}]
                    },
                    "bbox": [77, 214, 776, 232]
                }
            ]
        ]

        chunker = HierarchicalChunker(doc_id="test_index_doc")
        res = chunker.chunk_content_list(content_list_v2, doc_title="산업재해보상보험법", strategy="legal")

        # 제38조 2항 텍스트가 child_chunks 중 하나에 포함되어 있어야 함
        all_child_texts = " ".join(c["text"] for c in res["child_chunks"])
        self.assertIn("판정위원회의 심의에서 제외되는 질병", all_child_texts)
        self.assertIn("4.>", all_child_texts)
        self.assertIn("3판정위원회의 구성과 운영", all_child_texts)

        # general 전략에서도 테스트
        res_gen = chunker.chunk_content_list(content_list_v2, doc_title="일반문서", strategy="general")
        all_gen_texts = " ".join(c["text"] for c in res_gen["child_chunks"])
        self.assertIn("판정위원회의 심의에서 제외되는 질병", all_gen_texts)

    def test_reindex_preserves_section_reordering(self):
        """
        동일 페이지 내에서 사용자가 섹션 순서를 수동으로 변경한 경우,
        Re-index 후에도 사용자가 의도한 섹션 순서가 유지되는지 검증합니다.
        """
        etl_res = {
            "doc_id": "sec_reorder_doc",
            "doc_title": "섹션순서변경테스트",
            "strategy": "legal",
            "sections": [
                {
                    "id": "d_2222_s02",
                    "title": "제2장 (앞으로 이동됨)",
                    "level": 1,
                    "parent_chunk_ids": ["d_2222_p02"],
                    "child_chunk_ids": ["d_2222_c02"],
                    "page_range": [2, 2],
                },
                {
                    "id": "d_2222_s01",
                    "title": "제1장 (뒤로 이동됨)",
                    "level": 1,
                    "parent_chunk_ids": ["d_2222_p01"],
                    "child_chunk_ids": ["d_2222_c01"],
                    "page_range": [2, 2],
                },
            ],
            "parent_chunks": [
                {
                    "parent_chunk_id": "d_2222_p02",
                    "id": "d_2222_p02",
                    "section_id": "d_2222_s02",
                    "title": "제2장 부모",
                    "text": "제2장 부모 내용",
                    "token_estimate": 15,
                    "child_chunk_ids": ["d_2222_c02"],
                    "page_range": [2, 2],
                },
                {
                    "parent_chunk_id": "d_2222_p01",
                    "id": "d_2222_p01",
                    "section_id": "d_2222_s01",
                    "title": "제1장 부모",
                    "text": "제1장 부모 내용",
                    "token_estimate": 15,
                    "child_chunk_ids": ["d_2222_c01"],
                    "page_range": [2, 2],
                },
            ],
            "child_chunks": [
                {
                    "chunk_id": "d_2222_c02",
                    "parent_chunk_id": "d_2222_p02",
                    "parent_id": "d_2222_p02",
                    "section_id": "d_2222_s02",
                    "chunk_type": "paragraph",
                    "text": "제2장 자식 내용입니다.",
                    "page_number": 2,
                    "breadcrumbs": [],
                },
                {
                    "chunk_id": "d_2222_c01",
                    "parent_chunk_id": "d_2222_p01",
                    "parent_id": "d_2222_p01",
                    "section_id": "d_2222_s01",
                    "chunk_type": "paragraph",
                    "text": "제1장 자식 내용입니다.",
                    "page_number": 2,
                    "breadcrumbs": [],
                },
            ],
        }

        reindexed = HierarchicalChunker.reindex_etl_result(etl_res)

        # 사용자가 바꾼 순서대로 제2장이 첫 번째 섹션(s01), 제1장이 두 번째 섹션(s02)이 되어야 함
        self.assertEqual(reindexed["sections"][0]["title"], "제2장 (앞으로 이동됨)")
        self.assertEqual(reindexed["sections"][1]["title"], "제1장 (뒤로 이동됨)")
        self.assertEqual(reindexed["sections"][0]["id"], f"{reindexed['doc_id']}_s01")
        self.assertEqual(reindexed["sections"][1]["id"], f"{reindexed['doc_id']}_s02")

    def test_table_chunk_excludes_image_info(self):
        """테이블 청크 및 JSONL 내보내기에서 image_path, image_url, metadata.has_image가 제외되는지 검증"""
        content_list = [
            {
                "type": "table",
                "table_caption": ["테스트 표"],
                "html": "<table><tr><td>내용</td></tr></table>",
                "image_source": {"path": "images/table_001.png"},
                "page_idx": 1,
            }
        ]
        chunker = HierarchicalChunker(doc_id="table_test_doc")
        etl_res = chunker.chunk_content_list(content_list, doc_title="테이블테스트", strategy="general")

        child_chunks = etl_res["child_chunks"]
        self.assertEqual(len(child_chunks), 1)
        tbl_chunk = child_chunks[0]

        # 1. 청크 자체에 image_path, image_url이 없어야 함
        self.assertNotIn("image_path", tbl_chunk)
        self.assertNotIn("image_url", tbl_chunk)

        # 2. metadata에 has_image, image_path, image_url이 없어야 함
        self.assertNotIn("has_image", tbl_chunk["metadata"])
        self.assertNotIn("image_path", tbl_chunk["metadata"])
        self.assertNotIn("image_url", tbl_chunk["metadata"])

        # 3. JSONL 내보내기 시에도 해당 정보가 제외되어야 함
        jsonl_str = chunker.export_to_jsonl(etl_res)
        self.assertNotIn("image_path", jsonl_str)
        self.assertNotIn("image_url", jsonl_str)
        self.assertNotIn("has_image", jsonl_str)

        # 4. Re-index 후에도 제외 상태 유지 검증
        reindexed = HierarchicalChunker.reindex_etl_result(etl_res)
        reindexed_chunk = reindexed["child_chunks"][0]
        self.assertNotIn("image_path", reindexed_chunk)
        self.assertNotIn("image_url", reindexed_chunk)
        self.assertNotIn("has_image", reindexed_chunk.get("metadata", {}))

    def test_recalculate_section_hierarchy(self):
        # 파서가 level=2, level=3 등으로 건너뛰어 태깅한 섹션들 시뮬레이션
        sections = [
            {"id": "doc_s00", "title": "산재 질병 지침", "level": 0},
            {"id": "doc_s01", "title": "I.목적", "level": 2, "parent_section_id": "doc_s00"},
            {"id": "doc_s02", "title": "II.고시 적용기준", "level": 2, "parent_section_id": "doc_s00"},
            {"id": "doc_s03", "title": "1.공통요건", "level": 3, "parent_section_id": "doc_s02"},
            {"id": "doc_s04", "title": "가.경추간판탈출증", "level": 3, "parent_section_id": "doc_s03"},
        ]
        recalculated = HierarchicalChunker.recalculate_section_hierarchy(sections, doc_title="산재 질병 지침")

        # 루트: H0
        self.assertEqual(recalculated[0]["level"], 0)
        self.assertEqual(recalculated[0]["breadcrumbs"], ["산재 질병 지침"])

        # I.목적: 루트 직속 자식이므로 무조건 H1
        self.assertEqual(recalculated[1]["level"], 1)
        self.assertEqual(recalculated[1]["breadcrumbs"], ["산재 질병 지침", "I.목적"])

        # II.고시 적용기준: H1
        self.assertEqual(recalculated[2]["level"], 1)

        # 1.공통요건: II.고시 적용기준의 자식이므로 H2
        self.assertEqual(recalculated[3]["level"], 2)
        self.assertEqual(recalculated[3]["breadcrumbs"], ["산재 질병 지침", "II.고시 적용기준", "1.공통요건"])

        # 가.경추간판탈출증: 1.공통요건의 자식이므로 H3
        self.assertEqual(recalculated[4]["level"], 3)
        self.assertEqual(recalculated[4]["breadcrumbs"], ["산재 질병 지침", "II.고시 적용기준", "1.공통요건", "가.경추간판탈출증"])

    def test_reindex_updates_section_hierarchy(self):
        etl_res = {
            "doc_id": "test_reindex_doc",
            "doc_title": "가이드라인",
            "strategy": "general",
            "sections": [
                {"id": "test_reindex_doc_s00", "title": "가이드라인", "level": 0},
                {"id": "test_reindex_doc_s01", "title": "개요", "level": 2, "parent_section_id": "test_reindex_doc_s00", "page_range": [1, 1], "parent_chunk_ids": ["test_reindex_doc_p001"], "child_chunk_ids": ["test_reindex_doc_c001"]},
                {"id": "test_reindex_doc_s02", "title": "세부내용", "level": 3, "parent_section_id": "test_reindex_doc_s01", "page_range": [2, 2], "parent_chunk_ids": [], "child_chunk_ids": []},
            ],
            "parent_chunks": [
                {"parent_chunk_id": "test_reindex_doc_p001", "id": "test_reindex_doc_p001", "section_id": "test_reindex_doc_s01", "title": "개요 문맥", "text": "텍스트", "token_estimate": 10, "child_chunk_ids": ["test_reindex_doc_c001"], "page_range": [1, 1]}
            ],
            "child_chunks": [
                {"chunk_id": "test_reindex_doc_c001", "parent_chunk_id": "test_reindex_doc_p001", "section_id": "test_reindex_doc_s01", "chunk_type": "paragraph", "text": "단락", "token_estimate": 5, "page_number": 1, "breadcrumbs": []}
            ]
        }
        reindexed = HierarchicalChunker.reindex_etl_result(etl_res)

        # Re-index 후 sections level과 breadcrumbs 검증
        sec_root = reindexed["sections"][0]
        sec1 = reindexed["sections"][1]
        sec2 = reindexed["sections"][2]

        self.assertEqual(sec_root["level"], 0)
        self.assertEqual(sec1["level"], 1)  # H1으로 교정됨
        self.assertEqual(sec1["breadcrumbs"], ["가이드라인", "개요"])
        self.assertEqual(sec2["level"], 2)  # H2로 교정됨
        self.assertEqual(sec2["breadcrumbs"], ["가이드라인", "개요", "세부내용"])

        # Child chunk breadcrumbs도 동기화되었는지 검증
        child = reindexed["child_chunks"][0]
        self.assertEqual(child["breadcrumbs"], ["가이드라인", "개요"])

    def test_reindex_container_section_page_range_and_order(self):
        """
        직속 청크가 없고 하위 자식 섹션만 있는 컨테이너 섹션이
        초기 page_range=[1, 1]로 잘못되어 있더라도,
        하위 섹션들의 page_range([11, 15])를 상향식으로 반영하여
        I, II, III 뒤에 올바른 순서로 재정렬되는지 검증합니다.
        """
        etl_res = {
            "doc_id": "container_test",
            "doc_title": "컨테이너테스트",
            "strategy": "general",
            "sections": [
                {"id": "doc_s00", "title": "루트", "level": 0},
                {"id": "doc_s02", "title": "I. 목적", "level": 1, "parent_section_id": "doc_s00", "page_range": [3, 3], "parent_chunk_ids": [], "child_chunk_ids": ["c01"]},
                {"id": "doc_s03", "title": "II. 주요내용", "level": 1, "parent_section_id": "doc_s00", "page_range": [3, 3], "parent_chunk_ids": [], "child_chunk_ids": ["c02"]},
                {"id": "doc_s04", "title": "III. 적용기준", "level": 1, "parent_section_id": "doc_s00", "page_range": [5, 5], "parent_chunk_ids": [], "child_chunk_ids": ["c03"]},
                # IV는 직속 청크 없이 page_range=[1, 1]로 잘못 지정된 상태
                {"id": "doc_s01", "title": "IV. 조사 및 판정절차", "level": 1, "parent_section_id": "doc_s00", "page_range": [1, 1], "parent_chunk_ids": [], "child_chunk_ids": []},
                {"id": "doc_s07", "title": "1. 재해조사 절차", "level": 2, "parent_section_id": "doc_s01", "page_range": [11, 11], "parent_chunk_ids": [], "child_chunk_ids": ["c04"]},
                {"id": "doc_s08", "title": "2. 판정절차", "level": 2, "parent_section_id": "doc_s01", "page_range": [14, 15], "parent_chunk_ids": [], "child_chunk_ids": ["c05"]},
            ],
            "parent_chunks": [],
            "child_chunks": [
                {"chunk_id": "c01", "section_id": "doc_s02", "page_number": 3, "text": "목적 내용"},
                {"chunk_id": "c02", "section_id": "doc_s03", "page_number": 3, "text": "주요 내용"},
                {"chunk_id": "c03", "section_id": "doc_s04", "page_number": 5, "text": "적용 내용"},
                {"chunk_id": "c04", "section_id": "doc_s07", "page_number": 11, "text": "조사 내용"},
                {"chunk_id": "c05", "section_id": "doc_s08", "page_number": 14, "page_end": 15, "text": "판정 내용"},
            ]
        }
        reindexed = HierarchicalChunker.reindex_etl_result(etl_res)
        sec_titles = [s["title"] for s in reindexed["sections"]]

        # IV가 1위가 아닌 I, II, III 뒤에 올바르게 배치되었는지 검증
        self.assertEqual(sec_titles, [
            "루트",
            "I. 목적",
            "II. 주요내용",
            "III. 적용기준",
            "IV. 조사 및 판정절차",
            "1. 재해조사 절차",
            "2. 판정절차"
        ])

        # IV 섹션의 page_range가 하위 섹션 범위를 반영하여 [11, 15]로 동기화되었는지 검증
        iv_sec = next(s for s in reindexed["sections"] if s["title"] == "IV. 조사 및 판정절차")
        self.assertEqual(iv_sec["page_range"], [11, 15])

    def test_general_chunking_heading_parent_split(self):
        """일반 문서에서 H3 소제목 변경 시 누적 토큰(1600) 충족 시 Parent 청크가 분할되는지 검증"""
        chunker = HierarchicalChunker(doc_id="test_heading_split")
        long_bg = "본 연구의 배경입니다. 중요한 연구 과제로서 다양한 산업적 배경을 심층적으로 분석합니다. " * 80
        sample_content_list = [
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1. 서론"}], "level": 1},
                "page_idx": 0
            },
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1.1 연구 배경"}], "level": 3},
                "page_idx": 0
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": long_bg}]},
                "page_idx": 0
            },
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1.2 연구 목적"}], "level": 3},
                "page_idx": 1
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": "본 연구의 핵심 목적을 기술합니다."}]},
                "page_idx": 1
            },
        ]

        etl_res = chunker.chunk_content_list(sample_content_list, doc_title="연구보고서", strategy="general")

        parents = etl_res["parent_chunks"]
        children = etl_res["child_chunks"]

        # 1. 1600 토큰 충족 후 서로 다른 H3 제목에 따라 Parent가 분할되었는지 검증 (최소 2개)
        self.assertEqual(len(parents), 2)
        self.assertEqual(parents[0]["title"], "1.1 연구 배경")
        self.assertEqual(parents[1]["title"], "1.2 연구 목적")

        # 2. Child 청크의 metadata에 'heading'이 제거되었는지 검증
        self.assertNotIn("heading", children[0]["metadata"])
        self.assertNotIn("heading", children[-1]["metadata"])

    def test_general_chunking_heading_parent_smart_aggregation(self):
        """일반 문서에서 H3 소제목이 짧을 때(600 토큰 미만) 분할되지 않고 하나의 풍부한 Parent로 묶이는지 검증"""
        chunker = HierarchicalChunker(doc_id="test_heading_agg")
        sample_content_list = [
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1. 서론"}], "level": 1},
                "page_idx": 0
            },
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1.1 짧은 배경"}], "level": 3},
                "page_idx": 0
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": "짧은 배경입니다."}]},
                "page_idx": 0
            },
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1.2 짧은 목적"}], "level": 3},
                "page_idx": 1
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": "짧은 목적입니다."}]},
                "page_idx": 1
            },
        ]

        etl_res = chunker.chunk_content_list(sample_content_list, doc_title="연구보고서", strategy="general")
        parents = etl_res["parent_chunks"]
        children = etl_res["child_chunks"]
        # 누적 토큰이 600 미만이므로 1개의 부모 청크로 통합 보존되어야 함
        self.assertEqual(len(parents), 1)
        # 다수 H3 소제목 포괄 시 Parent 제목은 상위 섹션 제목으로 설정됨
        self.assertEqual(parents[0]["title"], "1. 서론")
        # Parent 헤더는 Section 레벨까지의 브레드크럼
        self.assertTrue(parents[0]["text"].startswith("[연구보고서 > 1. 서론]"))
        # Parent 본문에 두 소제목이 모두 포함되어 문맥 보존 (### 기호 없이 빈 줄 2개 등으로 분리)
        self.assertIn("1.1 짧은 배경", parents[0]["text"])
        self.assertIn("1.2 짧은 목적", parents[0]["text"])
        self.assertIn("\n\n\n1.2 짧은 목적", parents[0]["text"])

        # Child 청크의 text에 소제목(### 제외)이 포함되는지 검증
        self.assertEqual(len(children), 2)
        self.assertTrue(children[0]["text"].startswith("1.1 짧은 배경"))
        self.assertTrue(children[1]["text"].startswith("1.2 짧은 목적"))

        # JSONL 내보내기 시 parent_context_text 이중 헤더 방지 검증
        jsonl_str = chunker.export_to_jsonl(etl_res)
        records = [json.loads(line) for line in jsonl_str.strip().split("\n")]
        self.assertEqual(len(records), 2)
        for rec in records:
            pct = rec["parent_context_text"]
            # 이중 헤더(연속된 [브레드크럼]...[브레드크럼])가 없어야 함
            self.assertEqual(pct.count("[연구보고서"), 1)

    def test_general_chunking_heading_continuation_and_jsonl(self):
        """소제목 하위 본문이 512 토큰 초과 시 후속 청크에 '(계속)'이 주입되는지 및 JSONL 정합성 검증"""
        chunker = HierarchicalChunker(doc_id="test_heading_cont", preserve_newlines=True)
        long_text = "이 문장은 연구 배경에 대한 상세 설명입니다. " * 60
        sample_content_list = [
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1. 서론"}], "level": 1},
                "page_idx": 0
            },
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1.1 긴 배경"}], "level": 3},
                "page_idx": 0
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": long_text}]},
                "page_idx": 0
            },
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1.2 짧은 목적"}], "level": 3},
                "page_idx": 1
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": "목적 본문입니다."}]},
                "page_idx": 1
            },
        ]

        etl_res = chunker.chunk_content_list(sample_content_list, doc_title="연구보고서", strategy="general")
        children = etl_res["child_chunks"]

        # 1.1 긴 배경 아래 512 초과로 최소 2개 이상 분할되었는지 검증
        c1 = children[0]
        c2 = children[1]
        self.assertTrue(c1["text"].startswith("1.1 긴 배경"))
        self.assertTrue(c2["text"].startswith("1.1 긴 배경 (계속)"))
        # 둘 다 breadcrumbs는 섹션(1. 서론) 레벨까지 일관되게 유지
        self.assertEqual(c1["breadcrumbs"], ["연구보고서", "1. 서론"])
        self.assertEqual(c2["breadcrumbs"], ["연구보고서", "1. 서론"])

        # 마지막 1.2 짧은 목적 청크
        c3 = children[2]
        self.assertTrue(c3["text"].startswith("1.2 짧은 목적"))
        self.assertEqual(c3["breadcrumbs"], ["연구보고서", "1. 서론"])

        # JSONL 내보내기 검증
        jsonl_str = chunker.export_to_jsonl(etl_res)
        records = [json.loads(line) for line in jsonl_str.strip().split("\n")]
        for rec in records:
            pct = rec["parent_context_text"]
            self.assertTrue(pct.startswith("["))
            self.assertEqual(pct.count("[연구보고서"), 1)

    def test_general_chunking_table_inside_heading_not_split(self):
        """동일 Heading 하위에 본문+소형표+본문이 있을 때 하나의 composite Child 청크로 결합되는지 검증"""
        chunker = HierarchicalChunker(doc_id="test_table_no_split")
        sample_content_list = [
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1. 서론"}], "level": 1},
                "page_idx": 0
            },
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "1.1 연구 데이터"}], "level": 3},
                "page_idx": 0
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": "표에 대한 사전 설명 단락입니다."}]},
                "page_idx": 0
            },
            {
                "type": "table",
                "content": {
                    "html": "<table><tr><th>항목</th><th>수치</th></tr><tr><td>측정값</td><td>100</td></tr></table>",
                    "table_caption": [{"type": "text", "content": "측정 데이터표"}],
                    "table_footnote": []
                },
                "page_idx": 0
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": "표에 대한 사후 분석 단락입니다."}]},
                "page_idx": 0
            }
        ]

        etl_res = chunker.chunk_content_list(sample_content_list, doc_title="연구보고서", strategy="general")

        parents = etl_res["parent_chunks"]
        children = etl_res["child_chunks"]

        # 1. Heading 하위의 [본문1, 표, 본문2]가 단 1개의 Parent로 묶임
        self.assertEqual(len(parents), 1)
        self.assertEqual(parents[0]["title"], "1.1 연구 데이터")

        # 2. Child는 본문+소형표+본문이 결합된 1개의 composite 청크로 생성됨
        self.assertEqual(len(children), 1)
        c0 = children[0]
        self.assertEqual(c0["chunk_type"], "composite")
        self.assertTrue(c0["is_table"])
        self.assertFalse(c0["is_atomic_table"])
        self.assertEqual(len(c0["tables"]), 1)
        self.assertIn("측정 데이터표", c0["text"])
        self.assertIn("사전 설명", c0["text"])
        self.assertIn("사후 분석", c0["text"])
        self.assertIn("<table>", c0["raw_html"])

        # 3. Child가 해당 Parent ID를 바라봄
        self.assertEqual(c0["parent_chunk_id"], parents[0]["parent_chunk_id"])

    def test_dependent_micro_tables_packaged_into_single_composite_chunk(self):
        """사용자 스크린샷 케이스: 짧은문단 + 소형표 + 짧은문단 + 소형표 + 조건문단이 단 1개의 완결된 composite Child 청크로 묶이는지 검증"""
        chunker = HierarchicalChunker(doc_id="screenshot_case_doc")
        tbl1_html = (
            "<table>"
            "<tr><th>질병분류기호</th><th>질병명</th></tr>"
            "<tr><td>M50.0</td><td>척수병증을 동반한 경추간판장애</td></tr>"
            "<tr><td>M50.1</td><td>신경뿌리병증을 동반한 경추간판장애</td></tr>"
            "</table>"
        )
        tbl2_html = (
            "<table>"
            "<tr><th>분야</th><th>직종(직무내용)</th></tr>"
            "<tr><td>건설</td><td>용접공, 배관공, 형틀목공, 전기공</td></tr>"
            "<tr><td>조선</td><td>용접공, 배관공, 취부공, 사상공</td></tr>"
            "<tr><td>자동차</td><td>정비공</td></tr>"
            "<tr><td>기타</td><td>제조업 용접공</td></tr>"
            "</table>"
        )
        sample_content_list = [
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "2. 상병별 적용기준"}], "level": 2},
                "page_idx": 0
            },
            {
                "type": "title",
                "content": {"title_content": [{"type": "text", "content": "가. 경추간판탈출증"}], "level": 3},
                "page_idx": 0
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": "1) MRI상 이상 소견(추간판 탈출)이 있고, 해당과 전문의에 의해 아래의 상병명 확진"}]},
                "page_idx": 0
            },
            {
                "type": "table",
                "content": {
                    "html": tbl1_html,
                    "table_caption": [{"type": "text", "content": "상병코드표"}],
                    "table_footnote": []
                },
                "page_idx": 0
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": "2) 아래 직종 중 하나 이상에 해당"}]},
                "page_idx": 0
            },
            {
                "type": "table",
                "content": {
                    "html": tbl2_html,
                    "table_caption": [{"type": "text", "content": "해당직종표"}],
                    "table_footnote": []
                },
                "page_idx": 0
            },
            {
                "type": "paragraph",
                "content": {"paragraph_content": [{"type": "text", "content": "3) 해당 직종에서 근무기간 10년 이상, 유효기간 12개월 이내"}]},
                "page_idx": 0
            }
        ]

        etl_res = chunker.chunk_content_list(sample_content_list, doc_title="산재적용지침", strategy="general")
        children = etl_res["child_chunks"]

        # 전체가 단 1개의 composite Child 청크로 결합되어야 함!
        self.assertEqual(len(children), 1)
        comp_chunk = children[0]
        self.assertEqual(comp_chunk["chunk_type"], "composite")
        self.assertTrue(comp_chunk["is_table"])
        self.assertFalse(comp_chunk["is_atomic_table"])

        # 2개 표가 모두 text(마크다운), raw_html, metadata.tables에 보존되어야 함
        self.assertEqual(len(comp_chunk["tables"]), 2)
        self.assertEqual(comp_chunk["metadata"]["table_count"], 2)
        self.assertIn("M50.0", comp_chunk["text"])
        self.assertIn("자동차", comp_chunk["text"])
        self.assertIn("정비공", comp_chunk["text"])
        self.assertIn("10년 이상", comp_chunk["text"])
        
        # 복합 청크의 최상위 raw_html에는 문단(<p>)과 표(<table>)가 모두 포함되어야 함
        self.assertIn("<p>", comp_chunk["raw_html"])
        self.assertIn("MRI상 이상 소견", comp_chunk["raw_html"])
        self.assertIn("아래 직종 중 하나 이상", comp_chunk["raw_html"])
        self.assertIn("근무기간 10년 이상", comp_chunk["raw_html"])
        self.assertIn("<table>", comp_chunk["raw_html"])
        self.assertIn("M50.0", comp_chunk["raw_html"])

        # metadata.tables 내 개별 표는 순수 표 HTML로 보존되어야 함 (문단 미포함)
        self.assertIn("M50.0", comp_chunk["tables"][0]["raw_html"])
        self.assertNotIn("MRI상 이상 소견", comp_chunk["tables"][0]["raw_html"])
        self.assertIn("자동차", comp_chunk["tables"][1]["raw_html"])
        self.assertNotIn("근무기간 10년 이상", comp_chunk["tables"][1]["raw_html"])

        # JSONL 내보내기 검증
        jsonl = chunker.export_to_jsonl(etl_res)
        self.assertIn("composite", jsonl)
        self.assertIn("M50.0", jsonl)
        self.assertIn("정비공", jsonl)
        rec = json.loads(jsonl.strip().split("\n")[0])
        self.assertIn("tables", rec)
        self.assertEqual(len(rec["tables"]), 2)
        self.assertIn("상병코드표", rec["tables"][0]["caption"])
        self.assertIn("해당직종표", rec["tables"][1]["caption"])
        self.assertNotIn("table_caption", rec)
        self.assertNotIn("table_footnote", rec)

    def test_composite_table_individual_caption_footnote_editing(self):
        """복합 청크 내 개별 표의 caption, footnote 수정 후 JSONL 내보내기 시 반영 검증"""
        chunker = HierarchicalChunker(doc_id="comp_edit_test")
        sample_etl = {
            "doc_title": "복합표 편집 테스트",
            "sections": [{"id": "comp_edit_test_s01", "title": "제1장", "level": 1, "page": 1}],
            "parent_chunks": [{
                "id": "comp_edit_test_p001",
                "parent_chunk_id": "comp_edit_test_p001",
                "section_id": "comp_edit_test_s01",
                "text": "부모 문맥 텍스트",
                "token_estimate": 50,
            }],
            "child_chunks": [{
                "chunk_id": "comp_edit_test_c0001",
                "parent_chunk_id": "comp_edit_test_p001",
                "section_id": "comp_edit_test_s01",
                "chunk_type": "composite",
                "text": "복합 청크 본문 텍스트",
                "raw_html": "<table><tr><td>표1</td></tr></table><hr/><table><tr><td>표2</td></tr></table>",
                "page_number": 1,
                "page_end": 1,
                "breadcrumbs": ["제1장"],
                "tables": [
                    {"table_index": 0, "caption": "수정 전 표1", "footnote": "각주 1", "raw_html": "<table>1</table>"},
                    {"table_index": 1, "caption": "수정 전 표2", "footnote": "각주 2", "raw_html": "<table>2</table>"},
                ],
                "table_caption": "수정 전 표1 / 수정 전 표2",
                "table_footnote": "각주 1 / 각주 2",
            }]
        }

        # 사용자 UI 편집 시뮬레이션: 표 1, 표 2의 캡션과 각주를 개별 수정
        child = sample_etl["child_chunks"][0]
        child["tables"][0]["caption"] = "[표 1] 신규 산재 기준표"
        child["tables"][0]["footnote"] = "※ 2026년 개정 기준"
        child["tables"][1]["caption"] = "[표 2] 직종별 가중치 목록"
        child["tables"][1]["footnote"] = "※ 특수직종 제외"
        child["table_caption"] = None
        child["table_footnote"] = None

        jsonl = chunker.export_to_jsonl(sample_etl)
        rec = json.loads(jsonl.strip())

        self.assertEqual(rec["metadata"]["type"], "composite")
        self.assertNotIn("chunk_type", rec)
        self.assertNotIn("is_atomic_table", rec)
        self.assertTrue(rec["metadata"]["has_tables"])
        self.assertEqual(rec["metadata"]["table_count"], 2)
        self.assertIn("tables", rec)
        self.assertEqual(len(rec["tables"]), 2)
        self.assertEqual(rec["tables"][0]["caption"], "[표 1] 신규 산재 기준표")
        self.assertEqual(rec["tables"][0]["footnote"], "※ 2026년 개정 기준")
        self.assertEqual(rec["tables"][1]["caption"], "[표 2] 직종별 가중치 목록")
        self.assertEqual(rec["tables"][1]["footnote"], "※ 특수직종 제외")
        # 방안 A: 복합 청크는 최상위/metadata에 table_caption 및 table_footnote가 존재하지 않아야 함
        self.assertNotIn("table_caption", rec)
        self.assertNotIn("table_footnote", rec)
        self.assertNotIn("table_caption", rec.get("metadata", {}))
        self.assertNotIn("table_footnote", rec.get("metadata", {}))

    def test_reconstruct_legacy_composite_raw_html_order(self):
        """구버전 데이터에서 raw_html에 표만 있고 문단이 누락된 경우 문단+표+문단+표 순서대로 복원되는지 검증"""
        legacy_chunk = {
            "chunk_id": "test_c0008",
            "chunk_type": "composite",
            "text": "1) 첫 번째 조건 문단\n\n| 코드 | 이름 |\n| --- | --- |\n| A01 | 질병1 |\n\n2) 두 번째 직종 조건 문단\n\n| 분야 | 직종 |\n| --- | --- |\n| 건설 | 목공 |\n\n3) 마지막 기간 요건 문단",
            "raw_html": "<table><tr><td>A01</td><td>질병1</td></tr></table>\n<hr class=\"table-sep my-2\"/>\n<table><tr><td>건설</td><td>목공</td></tr></table>",
            "tables": [
                {"table_index": 0, "raw_html": "<table><tr><td>A01</td><td>질병1</td></tr></table>"},
                {"table_index": 1, "raw_html": "<table><tr><td>건설</td><td>목공</td></tr></table>"}
            ]
        }

        reconstructed = HierarchicalChunker.reconstruct_composite_raw_html(legacy_chunk)

        # 문단1 -> 표1 -> 문단2 -> 표2 -> 문단3 순서 검증
        idx_p1 = reconstructed.find("<p>1) 첫 번째 조건 문단</p>")
        idx_t1 = reconstructed.find("<table><tr><td>A01</td><td>질병1</td></tr></table>")
        idx_p2 = reconstructed.find("<p>2) 두 번째 직종 조건 문단</p>")
        idx_t2 = reconstructed.find("<table><tr><td>건설</td><td>목공</td></tr></table>")
        idx_p3 = reconstructed.find("<p>3) 마지막 기간 요건 문단</p>")

        self.assertNotEqual(idx_p1, -1)
        self.assertNotEqual(idx_t1, -1)
        self.assertNotEqual(idx_p2, -1)
        self.assertNotEqual(idx_t2, -1)
        self.assertNotEqual(idx_p3, -1)

        self.assertTrue(idx_p1 < idx_t1 < idx_p2 < idx_t2 < idx_p3)

    def test_heal_composite_chunks(self):
        """heal_composite_chunks가 구버전 청크 목록을 순회하며 누락된 raw_html을 순서대로 자동 치유하는지 검증"""
        chunks = [
            {
                "chunk_id": "c1",
                "chunk_type": "composite",
                "text": "문단 1\n\n| 표 |\n| --- |\n| 내용 |\n\n문단 2",
                "raw_html": "<table><tr><td>내용</td></tr></table>",
                "tables": [{"raw_html": "<table><tr><td>내용</td></tr></table>"}]
            },
            {
                "chunk_id": "c2",
                "chunk_type": "paragraph",
                "text": "일반 문단",
                "raw_html": ""
            }
        ]

        changed = HierarchicalChunker.heal_composite_chunks(chunks)
        self.assertTrue(changed)
        self.assertIn("<p>문단 1</p>", chunks[0]["raw_html"])
        self.assertIn("<table><tr><td>내용</td></tr></table>", chunks[0]["raw_html"])
        self.assertIn("<p>문단 2</p>", chunks[0]["raw_html"])

        # 두 번째 호출 시 이미 치유되었으므로 changed는 False
        changed2 = HierarchicalChunker.heal_composite_chunks(chunks)
        self.assertFalse(changed2)

    def test_chunk_type_and_metadata_type_consistency(self):
        """paragraph, table, composite, article 청크의 최상위 chunk_type과 metadata.type이 모두 일치하는지 검증"""
        chunker = HierarchicalChunker()

        # 1. 일반 문단 및 단독 표
        content_list = [
            {"type": "text", "text": "제1장 총칙"},
            {"type": "text", "text": "이 문서는 일반 문단 테스트입니다."},
            {
                "type": "table",
                "table_body": "<table><tr><th>항목</th><th>비고</th></tr><tr><td>A</td><td>100</td></tr></table>",
                "table_caption": "단독 표",
            },
            {"type": "text", "text": "제1조(목적) 이 조례는 복지 증진을 목적으로 한다. ① 모든 국민은 권리를 가진다."},
        ]

        etl_res = chunker.chunk_content_list(content_list, doc_title="규정집", strategy="legal")
        children = etl_res["child_chunks"]

        child_by_type = {c["chunk_type"]: c for c in children}
        self.assertIn("paragraph", child_by_type)
        self.assertIn("table", child_by_type)
        self.assertIn("article", child_by_type)

        # 문단형 검증
        para_chunk = child_by_type["paragraph"]
        self.assertEqual(para_chunk["chunk_type"], "paragraph")
        self.assertEqual(para_chunk["metadata"].get("type"), "paragraph")

        # 단독 표형 검증
        table_chunk = child_by_type["table"]
        self.assertEqual(table_chunk["chunk_type"], "table")
        self.assertEqual(table_chunk["metadata"].get("type"), "table")

        # 법령 조문형 검증
        article_chunk = child_by_type["article"]
        self.assertEqual(article_chunk["chunk_type"], "article")
        self.assertEqual(article_chunk["metadata"].get("type"), "article")

        # export_to_jsonl 에서도 metadata.type으로 일관되게 유지되는지 검증
        jsonl_lines = [json.loads(line) for line in chunker.export_to_jsonl(etl_res).strip().splitlines()]
        for r in jsonl_lines:
            self.assertNotIn("chunk_type", r)
            self.assertNotIn("is_atomic_table", r)
            self.assertIn(r["metadata"]["type"], ["paragraph", "table", "article"])

    def test_export_to_jsonl_metadata_and_tables_consistency(self):
        """JSONL 레코드 및 metadata 정제 규격(레거시 필드 6종 배제, metadata 내 tables 배제) 전수 검증"""
        chunker = HierarchicalChunker(doc_id="consistency_test")
        sample_etl = {
            "doc_title": "표준화 검증 문서",
            "sections": [{"id": "s01", "title": "제1장", "level": 1, "page": 1}],
            "parent_chunks": [{
                "id": "p001",
                "parent_chunk_id": "p001",
                "section_id": "s01",
                "text": "부모 문맥",
                "token_estimate": 20,
            }],
            "child_chunks": [
                {
                    "chunk_id": "c0001",
                    "parent_chunk_id": "p001",
                    "section_id": "s01",
                    "chunk_type": "paragraph",
                    "text": "일반 문단 내용",
                    "page_number": 1,
                    "breadcrumbs": ["제1장"],
                    "metadata": {"doc_title": "표준화 검증 문서", "type": "paragraph"},
                },
                {
                    "chunk_id": "c0002",
                    "parent_chunk_id": "p001",
                    "section_id": "s01",
                    "chunk_type": "table",
                    "text": "| 제목 | 내용 |\n| --- | --- |\n| A | B |",
                    "raw_html": "<table><tr><td>A</td><td>B</td></tr></table>",
                    "page_number": 2,
                    "breadcrumbs": ["제1장"],
                    "table_caption": "단독 표",
                    "table_footnote": "단독 각주",
                    "tables": [
                        {
                            "table_id": "c0002_t1",
                            "caption": "단독 표",
                            "footnote": "단독 각주",
                            "raw_html": "<table><tr><td>A</td><td>B</td></tr></table>",
                            "table_type": "complex_table",
                        }
                    ],
                    "metadata": {
                        "doc_title": "표준화 검증 문서",
                        "tables": [{"raw_html": "<table>...</table>"}],
                        "is_atomic_table": True,
                        "table_caption": "단독 표",
                    },
                },
                {
                    "chunk_id": "c0003",
                    "parent_chunk_id": "p001",
                    "section_id": "s01",
                    "chunk_type": "composite",
                    "text": "복합 본문\n| 1 | 2 |\n| --- | --- |\n| 3 | 4 |",
                    "raw_html": "<p>복합 본문</p><table>1</table><hr/><table>2</table>",
                    "page_number": 3,
                    "breadcrumbs": ["제1장"],
                    "tables": [
                        {"table_id": "c0003_t1", "caption": "표1", "footnote": "", "raw_html": "<table>1</table>", "table_type": "simple_table"},
                        {"table_id": "c0003_t2", "caption": "표2", "footnote": "", "raw_html": "<table>2</table>", "table_type": "complex_table"},
                    ],
                    "metadata": {
                        "doc_title": "표준화 검증 문서",
                        "tables": [{"raw_html": "..."}],
                    },
                },
            ],
        }

        jsonl = chunker.export_to_jsonl(sample_etl)
        records = [json.loads(line) for line in jsonl.strip().splitlines()]
        self.assertEqual(len(records), 3)

        for rec in records:
            self.assertEqual(rec["doc_id"], "consistency_test")
            self.assertEqual(rec["metadata"]["doc_id"], "consistency_test")
            self.assertEqual(rec["doc_title"], "표준화 검증 문서")
            self.assertEqual(rec["metadata"]["doc_title"], "표준화 검증 문서")

        # 1. 문단 청크 검증
        p_rec = records[0]
        self.assertNotIn("chunk_type", p_rec)
        self.assertNotIn("is_atomic_table", p_rec)
        self.assertNotIn("tables", p_rec)
        self.assertEqual(p_rec["metadata"]["type"], "paragraph")
        self.assertFalse(p_rec["metadata"]["has_tables"])
        self.assertEqual(p_rec["metadata"]["table_count"], 0)
        self.assertNotIn("tables", p_rec["metadata"])
        self.assertNotIn("is_table", p_rec["metadata"])

        # 2. 단독 표 청크 검증
        t_rec = records[1]
        self.assertNotIn("chunk_type", t_rec)
        self.assertNotIn("is_atomic_table", t_rec)
        self.assertNotIn("table_caption", t_rec)
        self.assertNotIn("table_footnote", t_rec)
        self.assertNotIn("tables", t_rec["metadata"])
        self.assertNotIn("is_table", t_rec["metadata"])
        self.assertNotIn("is_atomic_table", t_rec["metadata"])
        self.assertNotIn("table_caption", t_rec["metadata"])
        self.assertEqual(t_rec["metadata"]["type"], "table")
        self.assertTrue(t_rec["metadata"]["has_tables"])
        self.assertEqual(t_rec["metadata"]["table_count"], 1)
        self.assertIn("tables", t_rec)
        self.assertEqual(len(t_rec["tables"]), 1)
        self.assertEqual(t_rec["tables"][0]["caption"], "단독 표")
        self.assertEqual(t_rec["tables"][0]["footnote"], "단독 각주")
        self.assertNotIn("table_type", t_rec["tables"][0])

        # 3. 복합 청크 검증
        c_rec = records[2]
        self.assertNotIn("chunk_type", c_rec)
        self.assertNotIn("is_atomic_table", c_rec)
        self.assertNotIn("tables", c_rec["metadata"])
        self.assertEqual(c_rec["metadata"]["type"], "composite")
        self.assertTrue(c_rec["metadata"]["has_tables"])
        self.assertEqual(c_rec["metadata"]["table_count"], 2)
        self.assertIn("tables", c_rec)
        self.assertEqual(len(c_rec["tables"]), 2)
        self.assertNotIn("table_type", c_rec["tables"][0])
        self.assertNotIn("table_type", c_rec["tables"][1])

    def test_reindex_preserves_subheadings_and_articles(self):
        """reindex_etl_result 실행 시 소제목(H3), 법률 조문, Parent 브레드크럼 및 텍스트 헤더가 유지되는지 검증"""
        chunker = HierarchicalChunker(doc_id="reindex_subheading_test")
        sample_general = [
            {"type": "title", "content": {"title_content": [{"type": "text", "content": "1. 서론"}], "level": 1}, "page_idx": 0},
            {"type": "title", "content": {"title_content": [{"type": "text", "content": "1.1 배경"}], "level": 3}, "page_idx": 0},
            {"type": "paragraph", "content": {"paragraph_content": [{"type": "text", "content": "배경 내용입니다."}]}, "page_idx": 0},
            {"type": "title", "content": {"title_content": [{"type": "text", "content": "1.2 목적"}], "level": 3}, "page_idx": 0},
            {"type": "paragraph", "content": {"paragraph_content": [{"type": "text", "content": "목적 내용입니다."}]}, "page_idx": 0},
        ]
        etl_general = chunker.chunk_content_list(sample_general, doc_title="보고서", strategy="general")
        self.assertEqual(etl_general["child_chunks"][0]["breadcrumbs"], ["보고서", "1. 서론"])
        self.assertEqual(etl_general["child_chunks"][1]["breadcrumbs"], ["보고서", "1. 서론"])

        # Reindex
        reindexed_gen = HierarchicalChunker.reindex_etl_result(etl_general)
        self.assertEqual(reindexed_gen["child_chunks"][0]["breadcrumbs"], ["보고서", "1. 서론"])
        self.assertEqual(reindexed_gen["child_chunks"][1]["breadcrumbs"], ["보고서", "1. 서론"])
        self.assertTrue(reindexed_gen["child_chunks"][0]["text"].startswith("1.1 배경\n\n"))
        self.assertTrue(reindexed_gen["parent_chunks"][0]["text"].startswith("[보고서 > 1. 서론]"))

        # 법률 문서 검증
        sample_legal = [
            {"type": "text", "text": "제1장 총칙", "text_level": 1, "page_idx": 0},
            {"type": "text", "text": "제1조(목적) ① 목적 내용입니다.", "page_idx": 0},
        ]
        etl_legal = chunker.chunk_content_list(sample_legal, doc_title="사규", strategy="legal")
        self.assertEqual(etl_legal["child_chunks"][0]["breadcrumbs"], ["사규", "제1장 총칙"])

        reindexed_leg = HierarchicalChunker.reindex_etl_result(etl_legal)
        self.assertEqual(reindexed_leg["child_chunks"][0]["breadcrumbs"], ["사규", "제1장 총칙"])
        self.assertEqual(reindexed_leg["parent_chunks"][0]["breadcrumbs"], ["사규", "제1장 총칙"])
        self.assertEqual(reindexed_leg["parent_chunks"][0]["title"], "제1조(목적)")
        self.assertEqual(reindexed_leg["child_chunks"][0]["metadata"]["article_display"], "제1조(목적)")
        self.assertTrue(reindexed_leg["parent_chunks"][0]["text"].startswith("[사규 > 제1장 총칙]"))

    def test_pure_table_with_separated_caption_and_footnote_preserves_table_type(self):
        """표 제목 문단 + 표 본문 + 각주 문단이 입력될 때 composite가 아닌 table 청크로 보존되는지 검증"""
        chunker = HierarchicalChunker(doc_id="sep_table_test")
        sample = [
            {"type": "title", "content": {"title_content": [{"type": "text", "content": "1. 실적 보고"}], "level": 1}, "page_idx": 0},
            {"type": "paragraph", "content": {"paragraph_content": [{"type": "text", "content": "[표 1-1] 2024년 상반기 실적현황"}]}, "page_idx": 0},
            {
                "type": "table",
                "content": {
                    "html": "<table><tr><th>부서</th><th>목표</th><th>달성</th></tr><tr><td>영업</td><td>100</td><td>120</td></tr></table>",
                    "table_caption": [],
                    "table_footnote": []
                },
                "page_idx": 0
            },
            {"type": "paragraph", "content": {"paragraph_content": [{"type": "text", "content": "※ 출처: 재무기획팀 내부 데이터"}]}, "page_idx": 0}
        ]
        res = chunker.chunk_content_list(sample, doc_title="실적보고서", strategy="general")
        children = res["child_chunks"]

        # 단독 table 청크로 보존되어야 함 (composite로 변환되지 않음)
        self.assertEqual(len(children), 1)
        tbl_chunk = children[0]
        self.assertEqual(tbl_chunk["chunk_type"], "table")
        self.assertTrue(tbl_chunk["is_table"])
        self.assertTrue(tbl_chunk["is_atomic_table"])
        self.assertEqual(tbl_chunk["metadata"]["type"], "table")
        self.assertIn("**[표 제목: 2024년 상반기 실적현황]**", tbl_chunk["text"])
        self.assertIn("| 부서 | 목표 | 달성 |", tbl_chunk["text"])
        self.assertIn("| 영업 | 100 | 120 |", tbl_chunk["text"])
        self.assertIn("**[표 각주: 재무기획팀 내부 데이터]**", tbl_chunk["text"])

    def test_large_table_retains_all_rows(self):
        """대형 표라도 행을 자르지 않고 전체 Markdown Table을 보존하며, 불필요한 메타데이터(token_overflow, warning)를 생성하지 않는지 검증"""
        chunker = HierarchicalChunker(doc_id="large_table_test")
        rows = "".join(f"<tr><td>부서_{i}</td><td>담당업무_{i}_상세데이터항목</td><td>비고_{i}</td></tr>" for i in range(120))
        html = f"<table><tr><th>부서</th><th>업무</th><th>비고</th></tr>{rows}</table>"
        sample = [
            {
                "type": "table",
                "content": {
                    "html": html,
                    "table_caption": [{"type": "text", "content": "전사 업무분장표"}],
                    "table_footnote": [{"type": "text", "content": "2024년 1월 기준"}]
                },
                "page_idx": 0
            }
        ]
        res = chunker.chunk_content_list(sample, doc_title="조직도", strategy="general")
        tbl_chunk = res["child_chunks"][0]

        # 모든 행이 text에 보존되어야 함 (자르지 않음)
        self.assertEqual(tbl_chunk["chunk_type"], "table")
        self.assertIn("부서_0", tbl_chunk["text"])
        self.assertIn("부서_119", tbl_chunk["text"])
        self.assertIn("**[표 제목: 전사 업무분장표]**", tbl_chunk["text"])
        self.assertIn("**[표 각주: 2024년 1월 기준]**", tbl_chunk["text"])

        # 메타데이터에 token_overflow 및 warning이 없어야 함
        self.assertNotIn("token_overflow", tbl_chunk["metadata"])
        self.assertNotIn("warning", tbl_chunk["metadata"])

    def test_composite_chunk_table_markdown_format_consistency(self):
        """복합 청크 내의 표도 **[표 제목: ...]**, **[표 각주: ...]** 및 Markdown Table 형식을 동일하게 따르는지 검증"""
        chunker = HierarchicalChunker(doc_id="composite_format_test")
        sample = [
            {"type": "title", "content": {"title_content": [{"type": "text", "content": "1. 개요"}], "level": 1}, "page_idx": 0},
            {"type": "paragraph", "content": {"paragraph_content": [{"type": "text", "content": "다음은 분기별 지원금 안내입니다."}]}, "page_idx": 0},
            {
                "type": "table",
                "content": {
                    "html": "<table><tr><th>분기</th><th>금액</th></tr><tr><td>1분기</td><td>50만</td></tr></table>",
                    "table_caption": [{"type": "text", "content": "지원금 내역"}],
                    "table_footnote": [{"type": "text", "content": "신청자에 한함"}]
                },
                "page_idx": 0
            },
            {"type": "paragraph", "content": {"paragraph_content": [{"type": "text", "content": "위 기준에 따라 차등 지급됩니다."}]}, "page_idx": 0}
        ]
        res = chunker.chunk_content_list(sample, doc_title="지원금규정", strategy="general")
        comp_chunk = res["child_chunks"][0]

        self.assertEqual(comp_chunk["chunk_type"], "composite")
        self.assertIn("다음은 분기별 지원금 안내입니다.", comp_chunk["text"])
        self.assertIn("**[표 제목: 지원금 내역]**", comp_chunk["text"])
        self.assertIn("| 분기 | 금액 |", comp_chunk["text"])
        self.assertIn("| 1분기 | 50만 |", comp_chunk["text"])
        self.assertIn("**[표 각주: 신청자에 한함]**", comp_chunk["text"])
        self.assertIn("위 기준에 따라 차등 지급됩니다.", comp_chunk["text"])


    def test_build_and_strip_outer_table_html(self):
        """build_outer_table_html과 strip_table_meta_tags의 동작 및 멱등성 검증"""
        base_html = "<table><tr><td>1</td><td>2</td></tr></table>"
        outer_html = HierarchicalChunker.build_outer_table_html(base_html, caption="표 1", footnote="※ 각주 1")

        # 1. <caption>과 <tfoot>이 올바르게 주입되었는지 확인
        self.assertIn("<caption>표 1</caption>", outer_html)
        self.assertIn("<tfoot>", outer_html)
        self.assertTrue(outer_html.startswith("<table><caption>표 1</caption>"))
        self.assertTrue(outer_html.endswith("</tfoot></table>"))

        # 2. strip_table_meta_tags 호출 시 순수 테이블로 복원되는지 확인
        stripped = HierarchicalChunker.strip_table_meta_tags(outer_html)
        self.assertEqual(stripped, base_html)

        # 3. 갱신 호출 시 중복 없이 새로운 값으로 대체되는지 확인
        updated_outer = HierarchicalChunker.build_outer_table_html(outer_html, caption="새 제목", footnote="새 각주")
        self.assertIn("<caption>새 제목</caption>", updated_outer)
        self.assertNotIn("표 1", updated_outer)
        self.assertIn('<td colspan="2">새 각주</td>', updated_outer)
        self.assertNotIn("※ 각주 1", updated_outer)
        self.assertEqual(updated_outer.count("<caption>"), 1)
        self.assertEqual(updated_outer.count("<tfoot>"), 1)

    def test_get_table_max_cols_calculation(self):
        """표의 실제 최대 열 개수(max_cols) 계산 및 각주 colspan 자동 반영 검증"""
        # 1. 단순 3열 테이블
        table_html = "<table><tr><td>A</td><td>B</td><td>C</td></tr></table>"
        self.assertEqual(HierarchicalChunker.get_table_max_cols(table_html), 3)

        # 2. colspan이 포함된 복합 테이블 (구분(2) + 5열 = 7열)
        complex_table = """
        <table>
          <tr><td colspan="2">구분</td><td>2014</td><td>2015</td><td>2016</td><td>2017</td><td>2018</td></tr>
          <tr><td rowspan="6">질병</td><td>우울증</td><td>11</td><td>11</td><td>21</td><td>32</td><td>29</td></tr>
        </table>
        """
        self.assertEqual(HierarchicalChunker.get_table_max_cols(complex_table), 7)

        # 3. build_outer_table_html 주입 시 실제 7개 열로 colspan이 설정되는지 검증
        outer = HierarchicalChunker.build_outer_table_html(complex_table, caption="현황", footnote="* 자해행위 제외")
        self.assertIn('<td colspan="7">* 자해행위 제외</td>', outer)
        self.assertNotIn('colspan="100%"', outer)

    def test_normalize_raw_html_newlines(self):
        """raw_html 내의 개행 문자가 HTML 안전하게 <br/>로 치환되는지 검증"""
        raw = "<p>문단 1</p>\n\n<table>\n<tr>\n<td>셀 1\n셀 2</td>\n</tr>\n</table>\n\n<p>문단 2</p>"
        res = HierarchicalChunker.normalize_raw_html_newlines(raw)
        # 1. 문단과 표 사이의 \n\n이 <br/><br/>로 변환되었는지
        self.assertIn("<p>문단 1</p><br/><br/><table>", res)
        self.assertIn("</table><br/><br/><p>문단 2</p>", res)
        # 2. td 내부의 줄바꿈이 <br/>로 변환되었는지
        self.assertIn("<td>셀 1<br/>셀 2</td>", res)
        # 3. table 구조 태그 사이에 불필요한 개행이나 태그 밖 밀려남이 없는지
        self.assertNotIn("<table>\n<tr>", res)
        self.assertNotIn("\n", res)

    def test_outer_vs_inner_table_raw_html_separation(self):
        """단독 표 청크에서 chunk.tables[0].raw_html은 순수 HTML, chunk.raw_html은 caption/tfoot 포함 HTML인지 검증"""
        chunker = HierarchicalChunker(doc_id="single_table_test")
        sample = [
            {
                "type": "table",
                "content": {
                    "html": "<table><tr><th>항목</th><th>수치</th></tr><tr><td>A</td><td>100</td></tr></table>",
                    "table_caption": [{"type": "text", "content": "매출 지표"}],
                    "table_footnote": [{"type": "text", "content": "단위: 억원"}]
                },
                "page_idx": 0
            }
        ]
        res = chunker.chunk_content_list(sample, doc_title="재무보고서")
        tbl_chunk = res["child_chunks"][0]

        self.assertEqual(tbl_chunk["chunk_type"], "table")
        # 안쪽 raw_html: 순수 테이블 HTML (caption/tfoot 없음)
        inner_html = tbl_chunk["tables"][0]["raw_html"]
        self.assertNotIn("<caption>", inner_html)
        self.assertNotIn("<tfoot>", inner_html)
        self.assertIn("<th>항목</th>", inner_html)

        # 바깥쪽 raw_html: HTML5 caption 및 tfoot 포함
        outer_html = tbl_chunk["raw_html"]
        self.assertIn("<caption>매출 지표</caption>", outer_html)
        self.assertIn("<tfoot>", outer_html)
        self.assertIn("단위: 억원", outer_html)

    def test_composite_chunk_outer_raw_html_includes_caption_and_tfoot(self):
        """복합 청크의 바깥쪽 raw_html에는 문단과 표의 caption/tfoot이 올바르게 통합 결합되는지 검증"""
        chunker = HierarchicalChunker(doc_id="comp_table_test")
        sample = [
            {"type": "paragraph", "content": {"paragraph_content": [{"type": "text", "content": "상세 내역 안내입니다."}]}, "page_idx": 0},
            {
                "type": "table",
                "content": {
                    "html": "<table><tr><td>값</td></tr></table>",
                    "table_caption": [{"type": "text", "content": "부속 표"}],
                    "table_footnote": [{"type": "text", "content": "참조 주석"}]
                },
                "page_idx": 0
            }
        ]
        res = chunker.chunk_content_list(sample, doc_title="안내서", strategy="general")
        comp_chunk = res["child_chunks"][0]

        self.assertEqual(comp_chunk["chunk_type"], "composite")
        # 안쪽 raw_html: 순수
        self.assertNotIn("<caption>", comp_chunk["tables"][0]["raw_html"])
        self.assertNotIn("<tfoot>", comp_chunk["tables"][0]["raw_html"])

        # 바깥쪽 raw_html: 문단 + caption + tfoot
        outer_html = comp_chunk["raw_html"]
        self.assertIn("<p>상세 내역 안내입니다.</p>", outer_html)
        self.assertIn("<caption>부속 표</caption>", outer_html)
        self.assertIn("<tfoot>", outer_html)
        self.assertIn("참조 주석", outer_html)

    def test_rag_jsonl_export_outer_vs_inner_html(self):
        """export_to_jsonl 실행 시 record.tables[0].raw_html과 record.raw_html의 분리 및 완전성 검증"""
        chunker = HierarchicalChunker(doc_id="jsonl_table_test")
        sample_etl = {
            "metadata": {"doc_id": "jsonl_table_test", "doc_title": "JSONL 테스트 문서"},
            "parent_sections": [{"id": "s01", "title": "섹션 1", "level": 1}],
            "parent_chunks": [{"id": "p001", "parent_chunk_id": "p001", "section_id": "s01", "text": "부모 텍스트"}],
            "child_chunks": [
                {
                    "chunk_id": "c0001",
                    "parent_chunk_id": "p001",
                    "section_id": "s01",
                    "chunk_type": "table",
                    "text": "**[표 제목: 시험 성적]**\n| 과목 | 점수 |\n| --- | --- |\n| 수학 | 90 |\n**[표 각주: 만점 100점]**",
                    "raw_html": "<table><tr><td>수학</td><td>90</td></tr></table>",
                    "table_caption": "시험 성적",
                    "table_footnote": "만점 100점",
                    "page_number": 1,
                    "tables": [
                        {
                            "table_id": "c0001_t1",
                            "caption": "시험 성적",
                            "footnote": "만점 100점",
                            "raw_html": "<table><tr><td>수학</td><td>90</td></tr></table>",
                        }
                    ],
                    "metadata": {"has_tables": True},
                }
            ],
        }

        jsonl = chunker.export_to_jsonl(sample_etl)
        rec = json.loads(jsonl.strip().splitlines()[0])

        # 1. record.tables[0].raw_html은 순수 테이블
        inner = rec["tables"][0]["raw_html"]
        self.assertNotIn("<caption>", inner)
        self.assertNotIn("<tfoot>", inner)
        self.assertIn("<td>수학</td>", inner)

        # 2. record.raw_html은 완성형 바깥쪽 HTML
        outer = rec["raw_html"]
        self.assertIn("<caption>시험 성적</caption>", outer)
        self.assertIn("<tfoot>", outer)
        self.assertIn("만점 100점", outer)

    def test_html_table_extractor_ignores_tfoot_and_caption(self):
        """_HTMLTableExtractor가 tfoot과 caption을 일반 데이터 행으로 파싱하지 않는지 검증"""
        html_content = """
        <table>
          <caption>표 제목</caption>
          <tr><th>항목</th><th>값</th></tr>
          <tr><td>A</td><td>1</td></tr>
          <tfoot>
            <tr><td colspan="100%">각주 설명문</td></tr>
          </tfoot>
        </table>
        """
        parser = _HTMLTableExtractor()
        parser.feed(html_content)
        # 행 수는 헤더 1행 + 데이터 1행 = 2행이어야 함 (tfoot은 제외)
        self.assertEqual(len(parser.rows), 2)
        self.assertEqual(parser.rows[0], ["항목", "값"])
        self.assertEqual(parser.rows[1], ["A", "1"])

    def test_reindex_reconciles_broken_hierarchy_and_ghost_chunks(self):
        """
        ID 재정렬(reindex_etl_result) 실행 시:
        1. 상위 폴더 섹션에 잘못 잔존한 유령 자식 청크(ghost child chunk) ID 제거
        2. 부모-자식 간 section_id 불일치 및 고아 청크 정합성 자동 복구
        3. 각 섹션의 parent_chunk_ids 및 child_chunk_ids 완벽 재계산
        """
        raw_etl = {
            "doc_id": "test_integrity_doc",
            "doc_title": "업무 매뉴얼",
            "sections": [
                {
                    "id": "test_integrity_doc_s00",
                    "title": "업무 매뉴얼",
                    "level": 0,
                    "parent_section_id": None,
                    "parent_chunk_ids": [],
                    "child_chunk_ids": [],
                },
                {
                    "id": "test_integrity_doc_s01",
                    "title": "제2장 업무처리 지침 등",
                    "level": 1,
                    "parent_section_id": "test_integrity_doc_s00",
                    "parent_chunk_ids": [],
                    "child_chunk_ids": [],
                },
                {
                    "id": "test_integrity_doc_s02",
                    "title": "3. 주요 업무처리 지침 및 지시",
                    "level": 2,
                    "parent_section_id": "test_integrity_doc_s01",
                    "parent_chunk_ids": [],
                    # s02는 하위 섹션만 가진 폴더이나, 잘못된 유령 청크 ID c001이 등록되어 있는 상태 시뮬레이션
                    "child_chunk_ids": ["test_integrity_doc_c001"],
                },
                {
                    "id": "test_integrity_doc_s03",
                    "title": "마. 세부 지침",
                    "level": 3,
                    "parent_section_id": "test_integrity_doc_s02",
                    "parent_chunk_ids": ["test_integrity_doc_p001"],
                    "child_chunk_ids": ["test_integrity_doc_c001"],
                },
            ],
            "parent_chunks": [
                {
                    "parent_chunk_id": "test_integrity_doc_p001",
                    "id": "test_integrity_doc_p001",
                    "section_id": "test_integrity_doc_s03",
                    "title": "배경",
                    "text": "지침 배경 설명",
                    "token_estimate": 100,
                    "child_chunk_ids": ["test_integrity_doc_c001"],
                    "page_range": [10, 10],
                }
            ],
            "child_chunks": [
                {
                    "chunk_id": "test_integrity_doc_c001",
                    "parent_chunk_id": "test_integrity_doc_p001",
                    # 실제 소속 섹션은 s03
                    "section_id": "test_integrity_doc_s03",
                    "text": "지침 본문 내용",
                    "token_estimate": 50,
                    "page_number": 10,
                }
            ],
        }

        reindexed = HierarchicalChunker.reindex_etl_result(raw_etl)

        s_dict = {s["title"]: s for s in reindexed["sections"]}
        s02_reindexed = s_dict["3. 주요 업무처리 지침 및 지시"]
        s03_reindexed = s_dict["마. 세부 지침"]

        # 1. 상위 폴더 섹션 s02의 유령 청크 c001이 완전히 제거되어 빈 배열이어야 함
        self.assertEqual(s02_reindexed["parent_chunk_ids"], [])
        self.assertEqual(s02_reindexed["child_chunk_ids"], [])

        # 2. 실제 청크가 소속된 하위 섹션 s03에는 부모와 자식 청크가 정상 연결되어야 함
        self.assertEqual(len(s03_reindexed["parent_chunk_ids"]), 1)
        self.assertEqual(len(s03_reindexed["child_chunk_ids"]), 1)
        new_pid = s03_reindexed["parent_chunk_ids"][0]
        new_cid = s03_reindexed["child_chunk_ids"][0]

        reindexed_parent = reindexed["parent_chunks"][0]
        reindexed_child = reindexed["child_chunks"][0]

        self.assertEqual(reindexed_parent["parent_chunk_id"], new_pid)
        self.assertEqual(reindexed_parent["section_id"], s03_reindexed["id"])
        self.assertEqual(reindexed_child["chunk_id"], new_cid)
        self.assertEqual(reindexed_child["section_id"], s03_reindexed["id"])
        self.assertEqual(reindexed_child["parent_chunk_id"], new_pid)


if __name__ == "__main__":
    unittest.main()



# Nanopublication 导出映射

每条 claim → 一个 nanopublication，IRI = `np_uri`（`http://purl.org/nanopub/temp/npe/<case>/<claim_id>`，`temp` 命名空间表示尚未签名/发布；发布时可用 nanopub 工具生成 trusty URI）。

```
<np>#Head        { <np> a np:Nanopublication ; np:hasAssertion <np>#assertion ; np:hasProvenance <np>#provenance ; np:hasPublicationInfo <np>#pubinfo }
<np>#assertion   { <np>#claim a npe:AtomicClaim ; rdfs:label "statement" ;
                   npe:subject <np>#subject ; npe:predicate rel:<predicate> ; npe:object <np>#object ;
                   npe:polarity "positive" ; npe:modality "asserted" ; npe:claimKind "result" ; npe:q_<qualifier> "..." .
                   rel:<predicate> skos:closeMatch <RO/BFO/SIO URI> .  # 已核验标准本体对应时写出
                   <np>#subject rdfs:label "..." . <np>#object rdfs:label "..." ; npe:value ... ; npe:unit "..." .
                   <np>#subject rel:<predicate> <np>#object .   # 仅当 positive + asserted + 无限定条件时才写裸三元组 }
<np>#provenance  { <np>#assertion prov:wasDerivedFrom <np>#c01-e1 ; prov:wasQuotedFrom <doi/arxiv/urn:sha256> ;
                   cito:citesAsEvidence <source> ; npe:ecoEvidenceType eco:0000302 ;  # indirect 为 eco:0000305，反证用 cito:disagreesWith
                   npe:evidenceType "direct" ; npe:confidence "high" ; npe:confidenceBasis "..." ; npe:derivation "..." .
                   <np>#c01-e1 a npe:EvidenceSpan , oa:Annotation ; prov:value "quote" ; oa:hasSource <source> ; oa:hasSelector <np>#c01-e1-sel ;
                   dct:isPartOf <source> ; npe:page 3 ; npe:paragraph "p3.3" ;
                   npe:lineStart 14 ; npe:lineEnd 15 ; npe:charStart 120 ; npe:charEnd 171 ; npe:section "IV. DATA" ; npe:role "supports" .
                   <np>#c01-e1-sel a oa:TextQuoteSelector ; oa:exact "quote" .
                   <source> a fabio:ScholarlyWork ; dct:title "..." ; dct:creator "..." ; dct:issued "2018"^^xsd:gYear ; dct:identifier "arXiv:1809.06532v1" ; npe:sha256 "..." }
<np>#pubinfo     { <np> dct:created "..."^^xsd:dateTime ; npe:generatedBy "npe 2.0.0" ; npe:contentHash "..." ; npe:claimId "C01" ; npx:hasNanopubType npe:AtomicClaim ; npe:caseId "..." }
```

设计取舍：
- **限定/否定/推测断言不写裸三元组**：否则 `A increases X` 会被下游当成无条件事实。语义完整信息在 reified 的 `<np>#claim` 节点上。
- 谓词 IRI 在 `rel:` 命名空间；`relations.json` 的 `close_match` 给出已知对应（BFO part_of、RO located_in / interacts_with / positively/negatively regulates、prov:wasDerivedFrom、rdfs:subClassOf），下游可按需替换。
- 来源 IRI 优先 DOI，其次 URL/arXiv，最后 `urn:sha256:<文件哈希>`，保证总能回到唯一原件。
- 本仓库的自测用 rdflib 7 解析 TriG 与 JSON-LD，二者 quad 数一致（`benchmark/EVAL.md`）。

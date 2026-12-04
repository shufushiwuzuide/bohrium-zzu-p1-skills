Minimal call example — assertions only, no paper content

Satisfies 交付要求「最小调用示例：至少一组输入、调用方式和示意输出；示意输出须标明为示例」.
Everything here is SYNTHETIC. No claim comes from any challenge case, and no score is implied.

Files
  input/example.txt   a two-sentence pseudo-abstract
  expected/           the files produced by the commands below

Step 1 — extract paragraphs (one id per block)
    python scripts/nanopub.py extract examples/input/example.txt --out /app/work/example-source.json

Step 2 — write the assertion ledger: one checkable claim per assertion, with its qualifiers
         and a minimal verbatim quote (this is the reading step; the agent does it)

Step 3 — verify
    python scripts/nanopub.py check /app/work/nanopub.json \
        --source /app/work/example-source.json --out /app/work/qa.json

Step 4 — export
    python scripts/nanopub.py export /app/work/nanopub.json \
        --source /app/work/example-source.json \
        --case-id EXAMPLE-NOT-A-CASE --outdir /app/work/example-output --status success

What the example demonstrates
  * a paragraph with "and … and …" is split into separate assertions (拆得细)
  * each assertion carries metric/dataset qualifiers, so it can be judged (对得上)
  * evidence is one clause, not the whole paragraph (证据最小性)
  * evidence.source_id equals provenance.identifier, so the chain closes (追得回)
  * the export declares its relation vocabulary and a field dictionary (读得懂)

示意输出（示例，非正式案例结果）—— excerpt of examples/expected/assertions.tsv:

    assertion_id  subject   relation     object                       confidence  paragraph_id
    a001          Model A   OUTPERFORMS  Model B                      direct      p0001-b001
    a002          the gain  HAS_LIMITATION  not statistically significant  direct   p0001-b001

and the vocabulary block appended to examples/expected/assertions.trig:

    <urn:nanopub:vocabulary> {
      <urn:nanopub:vocab#OUTPERFORMS> <urn:nanopub:v#description> "the subject achieves a better measured result than the object (state metric and margin in qualifiers)" .
    }

This is an EXAMPLE. It is not a result for any official case, and the platform supplies the
real papers.

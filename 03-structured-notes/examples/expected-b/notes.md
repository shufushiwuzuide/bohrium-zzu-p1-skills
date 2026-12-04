# Notes — Synthetic example paper B

Source: `ex-b.txt`  
SHA-256: `f5facf0b52a5dc0adb5e4c02279cd69a9a451a58fc632bf11a8b2e454f235b71`

## Paper card

**Research Question**

**not reported** — the abstract reports a comparison but no question; searched abstract and method

**Data**

40 manually annotated records.

**Methods**

Linear baseline only; no encoder ablation.

**Key Findings**

A 9% gain on 40 records, without a significance test.

**Limitations**

The sample is two orders of magnitude smaller than the related work it cites.

## Section summaries

### Abstract (`s01`)

Reports a 9% gain on a 40-record sample without a significance test.

### Results (`s02`)

Stops at the point estimate; no variance is given.

## Notes

### Section `s01`

- **n001** A 9% gain was reported on 40 manually annotated records, with no significance test.
  - holds when: 40 records; manually annotated; no significance test
  - evidence @ `p0001-b002 (p.1)`: “9% gain on 40 manually annotated records”
  - confidence: reported
### Section `s02`

- **n002** The sample is two orders of magnitude smaller than the compared work, so the gain cannot be read as a reproduction.
  - evidence @ `p0001-b004 (p.1)`: “two orders of magnitude smaller”

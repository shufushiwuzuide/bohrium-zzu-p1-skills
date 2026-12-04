# Notes — Synthetic example paper

Source: `example.txt`  
SHA-256: `9069e03343635774b97ab3c7f490dd30fe40cac48ba551f63131054b714aebf1`

## Paper card

**Research Question**

**not reported** — the abstract states a measurement but no explicit question; searched abstract and results

**Data**

Held-out split of 1,000 synthetic rows, seed 1234.

**Methods**

12-layer encoder compared against a linear baseline.

**Key Findings**

A 2.5% gain that was not statistically significant; accuracy 91.4%.

**Limitations**

Only one seeded split was evaluated, so the variance of the gain is unknown.

## Section summaries

### Abstract (`s01`)

States the measured gain and that it was not significant.

### Results (`s02`)

Reports the accuracy reached on the same split.

## Notes

### Section `s01`

- **n001** A 2.5% gain on a 1,000-row held-out split (seed 1234) was not statistically significant.
  - holds when: held-out split; 1,000 rows; seed 1234
  - evidence @ `p0001-b002 (p.1)`: “2.5% gain on a held-out split of 1,000 rows (seed 1234)”
  - confidence: reported
### Section `s02`

- **n002** Accuracy reached 91.4% on the same held-out split.
  - holds when: same split
  - evidence @ `p0001-b004 (p.1)`: “Accuracy reached 91.4% on the same split”
  - confidence: reported

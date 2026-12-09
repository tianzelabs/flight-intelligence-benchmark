# Multi-source matrix

| tier | scenario | passes | accuracy | tokens/correct | mean steps | median s | s/correct |
|---|---|---:|---:|---:|---:|---:|---:|
| poly_iq4xs | raw_semantic_v5 | 1/9 | 0.1111 | 601669.0 | 4.0 | 141.432 | 1022.9 |
| poly_iq4xs | star_semantic | 4/9 | 0.4444 | 77741.5 | 3.78 | 31.687 | 111.0 |
| llama_iq4xs | raw_semantic_v5 | 4/9 | 0.4444 | 141822.2 | 3.78 | 68.245 | 285.8 |
| llama_iq4xs | star_semantic | 6/9 | 0.6667 | 47241.0 | 3.22 | 45.595 | 95.5 |

## Per question

| question | poly_iq4xs raw_semantic_v5 | poly_iq4xs star_semantic | llama_iq4xs raw_semantic_v5 | llama_iq4xs star_semantic |
|---|---|---|---|---|
| Q01 | . | . | . | P |
| Q02 | . | . | . | P |
| Q03 | . | P | P | . |
| Q04 | . | . | . | P |
| Q05 | . | P | . | P |
| Q06 | P | P | P | P |
| Q07 | . | . | P | . |
| Q08 | . | P | P | . |
| Q09 | . | . | . | P |

## Central comparison

- **poly_iq4xs**: raw_semantic_v5 1/9 vs star_semantic 4/9 (+3 items).
- **llama_iq4xs**: raw_semantic_v5 4/9 vs star_semantic 6/9 (+2 items).

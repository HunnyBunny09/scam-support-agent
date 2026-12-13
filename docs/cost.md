# Cost estimate (NFR-06)

**Price source.** OpenAI API pricing for `gpt-6-luna`: USD 0.10 per million input tokens, USD 0.50 per million output
tokens, cached input USD 0.01 per million (OpenAI pricing page as reported on 9 December 2026; checked 13 December 2026).
Exchange rate assumed: USD 1 = RM 4.20 (check on the day).

**Measured per case** (audit log token counts, both practice sets, 120 cases each):

| Policy | Model calls per case | Input tokens | Output tokens | USD per case | RM per case |
| --- | --- | --- | --- | --- | --- |
| 1.0 (experiment E0) | 1.78 | 2,456 | 534 | 0.00051 | 0.0022 |
| **1.1, in force (experiment E1)** | 2.22 | 3,133 | 705 | **0.00067** | **0.0028** |

Version 1.1 costs more per case because the agent keeps the chat open while it waits to place an emergency hold.

**Per month, 20,000 cases** (policy 1.1): 20,000 × USD 0.00067 = **about USD 13.3, about RM 56 a month** at list price,
before prompt caching (the fixed 1,000-token prompt qualifies for cached input, which would lower it further).

**Context with the A9 figures.** The model is a very small part of the cost. In the practice sets 87% of cases still go
to a person (the A8 matrix requires it for T2 and above and high bands); at RM 12 per human-handled case that is about
RM 10 per case on average, against RM 0.003 for the model. One missed scam (RM 2,400) costs more than 40 years of model
use at this volume. The economics therefore favour more protection (CR-002) over token savings.

| Scenario | Helper | Active | Passive | HTTP |
|---|---|---|---|---|
| A-off | off | FAIL (0/38): PORT -> 500 Illegal PORT command. | PASS (38/38) | PASS (38/38) |
| A-on | on | PASS (38/38) | PASS (38/38) | - |
| B-off | off | PARTIAL (9/39) | FAIL (0/39): control connect failed: [Errno 111] Connectio | PARTIAL (19/39) |
| B-off-pasvaddr | off+pasv_address | - | PARTIAL (19/39) | - |
| B-on | on | PARTIAL (9/39) | PARTIAL (19/39) | - |
| baseline | n/a | PASS (38/38) | PASS (38/38) | PASS (38/38) |

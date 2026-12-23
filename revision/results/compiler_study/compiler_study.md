220 of 300 contracts compile with both versions (80 excluded by their pragma, 0 do not compile).

| Compiler | Optimizer | Mean creation bytecode (B) | Mean runtime bytecode (B) |
|---|---|---|---|
| 0.8.20 | off | 20936.5 | 17566.0 |
| 0.8.20 | on | 10462.3 | 8815.4 |
| 0.8.26 | off | 20671.6 | 17491.1 |
| 0.8.26 | on | 10323.6 | 8761.4 |

Compiler version, creation bytecode: -1.3% (optimizer off), -1.3% (on). Optimizer: -50.0% (0.8.20), -50.1% (0.8.26).

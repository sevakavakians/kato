# KATO Reference Documentation

**Audience**: All users - Quick reference for technical specifications

Welcome to the KATO reference documentation! This section provides technical specifications, API references, configuration variables, and glossaries.

## 📚 Documentation Overview

### API Reference
- **[Complete API Reference](api/)** - All endpoints with examples
- **[Session Endpoints](api/sessions.md)** - Session management API
- **[Observation Endpoints](api/observations.md)** - Data input API
- **[Prediction Endpoints](api/predictions.md)** - Prediction retrieval API

### Configuration Reference
- **[Environment Variables](configuration-vars.md)** - Complete env var reference
- **[Session Configuration](session-configuration.md)** - Session config options

### Data Specifications
- **[Database Schema](database-schema.md)** - Complete field-level reference for ClickHouse, Redis, and Qdrant
- **[Prediction Object](prediction-object.md)** - Every prediction field with its formula, a table of the metrics, and their measured accuracy
- **[Potential Weights](session-configuration.md#potential-weights)** - Setting the weights of the default ranking score for a session
- **[Ranking Benchmark](ranking-benchmark.md)** - Which `rank_sort_algo` to use: every ranking key measured on a running instance, on eight kinds of data
- **[Pattern Object](pattern-object.md)** - Pattern data structure
- **[Observation Object](observation-object.md)** - Observation format

### Error Reference
- **[Error Codes](error-codes.md)** - HTTP status codes and meanings
- **[Exception Types](exception-types.md)** - Python exception hierarchy

### Specifications
- **[Logging Specification](logging-specification.md)** - Logging system specification
- **[Performance Guide](performance-guide.md)** - Performance specifications and tuning
- **[Architecture Mode](mode-switching.md)** - Hybrid is the only mode; there is no mode switch
- **[Filter Pipeline Guide](filter-pipeline-guide.md)** - MinHash/LSH tuning

### Terminology
- **[Glossary](glossary.md)** - Complete terminology reference

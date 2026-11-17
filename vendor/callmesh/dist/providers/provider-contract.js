"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.ConnectorAdmissionError = void 0;
/** This error is emitted only before provider submission has begun. */
class ConnectorAdmissionError extends Error {
    definiteNoSubmission = true;
    constructor(message) { super(message); this.name = 'ConnectorAdmissionError'; }
}
exports.ConnectorAdmissionError = ConnectorAdmissionError;
//# sourceMappingURL=provider-contract.js.map
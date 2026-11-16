(function exposeRequestGuard(root) {
  class RequestGuard {
    constructor() {
      this.generation = 0;
      this.controller = null;
    }

    start(controller) {
      this.cancel();
      this.controller = controller;
      return ++this.generation;
    }

    cancel() {
      this.controller?.abort();
      this.controller = null;
      this.generation++;
    }

    isCurrent(generation) {
      return generation === this.generation;
    }

    finish(generation) {
      if (!this.isCurrent(generation)) return false;
      this.controller = null;
      return true;
    }
  }

  const api = {RequestGuard};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.DiyaRequestGuard = api;
})(globalThis);

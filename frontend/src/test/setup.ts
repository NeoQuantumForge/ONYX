import "@testing-library/jest-dom/vitest";

if (typeof globalThis.ResizeObserver === "undefined") {
  class ResizeObserverStub {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  globalThis.ResizeObserver = ResizeObserverStub;
}

if (typeof globalThis.DOMMatrixReadOnly === "undefined") {
  class DOMMatrixStub {
    m22 = 1;
    m41 = 0;
    m42 = 0;
  }
  // @ts-expect-error minimal jsdom stub for React Flow viewport transforms
  globalThis.DOMMatrixReadOnly = DOMMatrixStub;
}

if (typeof HTMLCanvasElement !== "undefined") {
  // jsdom logs an unimplemented error on getContext(); return null cleanly for WebGL feature detection
  Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
    configurable: true,
    value: () => null,
  });
}

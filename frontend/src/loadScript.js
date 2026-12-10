// A third-party script (the Razorpay checkout), loaded once when it is first needed.
export function loadScript(src) {
  return new Promise((resolve, reject) => {
    if (document.querySelector(`script[src="${src}"]`)) { resolve(); return; }
    const s = document.createElement("script");
    s.src = src; s.onload = resolve; s.onerror = () => reject(new Error("Could not load the payment window."));
    document.head.appendChild(s);
  });
}

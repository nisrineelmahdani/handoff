export async function localPython<T>(action: string, input: object): Promise<T> {
  const worker = new Worker("/incident-worker.mjs", { type: "module" });
  let timer: number | undefined;
  try {
    return await new Promise<T>((resolve, reject) => {
      timer = window.setTimeout(reject, 45000);
      worker.onerror = () => reject();
      worker.onmessage = ({ data }) => data ? resolve(data.value) : reject();
      worker.postMessage({ ...input, action });
    });
  } finally {
    window.clearTimeout(timer);
    worker.terminate();
  }
}

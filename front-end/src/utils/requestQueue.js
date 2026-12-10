// The gateway limits requests per user (a burst of 30, then 10 a second). An export asks for every image of a
// deck at once, so those downloads go a few at a time, and one that is still refused waits and tries again.
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export function createRequestQueue({ concurrency = 4, retryDelays = [600, 1500, 3000], wait = sleep } = {}) {
  let running = 0;
  const waiting = [];

  const next = () => {
    if (running >= concurrency || !waiting.length) return;
    running += 1;
    waiting.shift()();
  };

  const withRetry = async (request) => {
    for (let attempt = 0; ; attempt += 1) {
      try {
        return await request();
      } catch (error) {
        if (error?.status !== 429 || attempt >= retryDelays.length) throw error;
        await wait(retryDelays[attempt]);
      }
    }
  };

  return (request) => new Promise((resolve, reject) => {
    waiting.push(() => {
      withRetry(request).then(resolve, reject).finally(() => {
        running -= 1;
        next();
      });
    });
    next();
  });
}

// "Next step" on a result asks the course plan to open its next planned question or lesson directly.
const CONTINUE = "lecturepilot.continue";

export function markContinue(cid: string) {
  sessionStorage.setItem(CONTINUE, cid);
}

/** True once after markContinue(cid); clears the flag. */
export function takeContinue(cid: string) {
  if (sessionStorage.getItem(CONTINUE) !== cid) return false;
  sessionStorage.removeItem(CONTINUE);
  return true;
}

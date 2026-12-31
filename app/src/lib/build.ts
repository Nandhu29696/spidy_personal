/** The commit this app was built from, shown at the foot of More.
 *  `git archive` (which makes the server package) writes it into STAMP: see .gitattributes. A build made any other
 *  way gives it in EXPO_PUBLIC_SPIDY_COMMIT, or says "development". */
const STAMP = "$Format:%h$";

export function commitOf(given: string | undefined, stamp: string): string {
  return given || (/^[0-9a-f]{7,40}$/.test(stamp) ? stamp : "development");
}

export const COMMIT = commitOf(process.env.EXPO_PUBLIC_SPIDY_COMMIT, STAMP);

import { configure } from "@testing-library/react";

// One second is too short on a busy machine, where opening the first page of a file takes most of it. A wait still ends as soon as the element
// is there, and it stays below the test's own limit (vite.config.ts), so a stuck page is printed instead of a bare timeout.
configure({ asyncUtilTimeout: 5_000 });

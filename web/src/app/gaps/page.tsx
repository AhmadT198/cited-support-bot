import type { Metadata } from "next";
import { Gaps } from "./gaps";

export const metadata: Metadata = { title: "Docs gaps" };
export default function Page() { return <Gaps />; }

import { useQuery } from "@tanstack/react-query";
import { listDevices } from "../api/client";

export function useDevices() {
  return useQuery({
    queryKey: ["devices"],
    queryFn:  listDevices,
    staleTime: 30_000,
    retry: 2,
  });
}

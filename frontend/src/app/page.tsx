"use client"

import { useEffect } from "react"
import { useRouter } from "next/navigation"
import { useAuth } from "@/components/providers/AuthProvider"
import { PageLoader } from "@/components/shared/LoadingSpinner"

export default function Home() {
  const { user, loading } = useAuth()
  const router = useRouter()

  useEffect(() => {
    if (!loading) {
      if (user) {
        router.push("/projects")
      } else {
        router.push("/login")
      }
    }
  }, [user, loading, router])

  return <PageLoader />
}

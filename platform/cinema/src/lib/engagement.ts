/**
 * Tezkino-native likes + comments client (auth via Mini App initData or web cookie).
 */
import {
    api,
    type CommentPage,
    type Engagement,
    type TitleComment,
    type VoteValue,
} from './api'
import { authHeaders } from './identity'

function meHeaders(): Record<string, string> {
    return authHeaders() ?? {}
}

function authRequired(): Error & { code: string } {
    const err = new Error('auth_required') as Error & { code: string }
    err.code = 'auth_required'
    return err
}

export async function fetchEngagement(contentId: number): Promise<Engagement> {
    const { data } = await api.get<Engagement>(`/catalog/${contentId}/engagement`, {
        headers: meHeaders(),
    })
    return data
}

export async function putVote(contentId: number, vote: VoteValue | null): Promise<Engagement> {
    const h = authHeaders()
    if (!h) throw authRequired()
    const { data } = await api.put<Engagement>(`/me/votes/${contentId}`, { vote }, { headers: h })
    return data
}

export async function fetchComments(
    contentId: number,
    opts?: { limit?: number; offset?: number },
): Promise<CommentPage> {
    const { data } = await api.get<CommentPage>(`/catalog/${contentId}/comments`, {
        params: { limit: opts?.limit ?? 20, offset: opts?.offset ?? 0 },
        headers: meHeaders(),
    })
    return data
}

export async function postComment(contentId: number, body: string): Promise<TitleComment> {
    const h = authHeaders()
    if (!h) throw authRequired()
    const { data } = await api.post<TitleComment>(
        `/catalog/${contentId}/comments`,
        { body },
        { headers: h },
    )
    return data
}

export async function deleteComment(commentId: number): Promise<void> {
    const h = authHeaders()
    if (!h) throw authRequired()
    await api.delete(`/me/comments/${commentId}`, { headers: h })
}

export async function reportComment(commentId: number): Promise<{ status: string; hidden: boolean }> {
    const h = authHeaders()
    if (!h) throw authRequired()
    const { data } = await api.post<{ status: string; hidden: boolean }>(
        `/me/comments/${commentId}/report`,
        {},
        { headers: h },
    )
    return data
}

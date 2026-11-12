import { useParams } from 'react-router-dom'
import { useCatalogItem } from '../../../lib/api'
import DetailView from '../components/DetailView'

/** /title/:id — resolve a catalog title by its primary id. */
export default function TitlePage() {
    const { id } = useParams<{ id: string }>()
    const contentId = Number(id)
    const { data, isPending, isError, error } = useCatalogItem(contentId)

    return <DetailView data={data} isPending={isPending} isError={isError} error={error} />
}

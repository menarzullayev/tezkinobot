import { useParams } from 'react-router-dom'
import { useCatalogByCode } from '../../../lib/api'
import DetailView from '../components/DetailView'

/** /code/:numericId — resolve a catalog title by its public numeric code. */
export default function CodePage() {
    const { numericId } = useParams<{ numericId: string }>()
    const code = Number(numericId)
    const { data, isPending, isError, error } = useCatalogByCode(code)

    return <DetailView data={data} isPending={isPending} isError={isError} error={error} />
}
